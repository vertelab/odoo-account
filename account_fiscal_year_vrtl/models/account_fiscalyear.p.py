"""Account Fiscal Year model — inherits OCA's account.fiscal.year."""

import logging

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.safe_eval import safe_eval

_logger = logging.getLogger(__name__)


class AccountFiscalYear(models.Model):
    _inherit = "account.fiscal.year"
    _order = "date_from, id"

    period_ids = fields.One2many(
        "account.period",
        "fiscalyear_id",
        string="Periods",
    )
    state = fields.Selection(
        [("draft", "Open"), ("done", "Closed")],
        string="Status",
        readonly=True,
        default="draft",
    )

    @api.constrains("date_from", "date_to")
    def _check_duration(self):
        """Validate date_from <= date_to (complement to OCA's _check_dates)."""
        for fy in self:
            if fy.date_from and fy.date_to and fy.date_to < fy.date_from:
                raise ValidationError(
                    _("Fiscal year '%s': end date must be after start date.", fy.name)
                )

    def find(self, dt=None, exception=True):
        """Find fiscal year containing a date.

        Args:
            dt: Date string (default: today)
            exception: If True, raise error when not found

        Returns:
            account.fiscal.year record
        """
        if dt is None:
            dt = fields.Date.context_today(self)
        fy = self.search([
            ("company_id", "=", self.env.company.id),
            ("date_from", "<=", dt),
            ("date_to", ">=", dt),
        ], limit=1)
        if not fy and exception:
            raise ValidationError(
                _("No fiscal year defined for date %s. Please create a fiscal year first.", dt)
            )
        return fy

    def finds(self, dt=None, exception=True):
        """Find all fiscal years for a date (usually one, but can be multiple)."""
        if dt is None:
            dt = fields.Date.context_today(self)
        fys = self.search([
            ("company_id", "=", self.env.company.id),
            ("date_from", "<=", dt),
            ("date_to", ">=", dt),
        ])
        if not fys and exception:
            raise ValidationError(
                _("No fiscal year defined for date %s.", dt)
            )
        return fys

    @api.model
    # #if VERSION >= "19.0"
    def name_search(self, name="", domain=None, operator="ilike", limit=100):
        # 19.0 renamed the ``args`` parameter to ``domain``, and name_get() was
        # removed in 17.0 -- build the (id, display_name) pairs by hand.
        return self._fiscal_year_name_search(name, domain, operator, limit)
    # #else
    def name_search(self, name="", args=None, operator="ilike", limit=100):
        return self._fiscal_year_name_search(name, args, operator, limit)
    # #endif

    @api.model
    def _fiscal_year_name_search(self, name, domain, operator, limit):
        """Search by name OR by the caller's domain.

        The name match is ORed with the caller's domain (the web client sends
        ``[["company_id", "=", N]]`` with an empty name). The OR has to be
        written infix -- a prefix ``"|"`` with a single operand is a syntax
        error, which is what broke account18.azzar.org on 2026-12-10.
        """
        # The OR must be INFIX: ("name", op, name) OR (caller's domain).
        # A prefix "|" is only valid when both operands follow it, so
        # ["|", ("name", ...)] and [domain..., "|", ("name", ...)] are both
        # rejected by Odoo with "Domain ... is syntactically not correct."
        caller = list(domain or [])
        if caller:
            search_domain = ["|"] + caller + [("name", operator, name)]
        else:
            search_domain = [("name", operator, name)]
        recs = self.search(search_domain, limit=limit)
        return [(rec.id, rec.display_name) for rec in recs]

    def action_draft(self):
        """Re-open a closed fiscal year."""
        for fy in self:
            fy.state = "draft"
            fy.mapped("period_ids").write({"state": "draft"})

    def _set_state(self):
        """Set fiscal year state to 'done' if ALL child periods are 'done'."""
        for fy in self:
            if all(p.state == "done" for p in fy.period_ids):
                fy.state = "done"

    def _get_date_range_type(self, xmlid):
        """Return this company's date.range.type for the given xmlid.

        date.range.type is per company (OCA) and the multi-company rule hides
        another company's types, so the record created by our data file --
        which lands in the company active at install time -- is invisible to
        every other company. That is what made a second company unable to open
        a fiscal year: "Typ av datumintervall, Month ... inte läsa tillgång".

        The fix: take the data-file record as a template and clone it per
        company on first use. The clone keeps the same name, unit, duration,
        allow_overlap and name_expr, so behaviour is identical.
        """
        company = self.company_id or self.env.company

        # The xmlid points at the record the data file created, which lives in
        # whatever company was active at install time. sudo() bypasses the
        # multi-company rule that would otherwise hide it.
        template = self.env.ref(
            "account_fiscal_year_vrtl.%s" % xmlid, raise_if_not_found=False
        ).sudo()
        if not template:
            return False

        if not company:
            return template
        if template.company_id == company:
            return template

        # sudo(): the multi-company rule on date.range.type would otherwise
        # hide the very record we are looking for, and the copy would fail
        # with an access error instead of creating the type.
        existing = self.env["date.range.type"].sudo().search([
            ("name", "=", template.name),
            ("company_id", "=", company.id),
            ("unit_of_time", "=", template.unit_of_time),
        ], limit=1)
        if existing:
            return existing

        clone = template.sudo().copy({
            "company_id": company.id,
            "name": template.name,
        })
        _logger.info(
            "Created date range type '%s' for company '%s'",
            template.name, company.name,
        )
        return clone

    def _date_range_name(self, date_range_type, date_start):
        """Render a date.range name from the type's name_expr.

        The type owns the naming convention (``M2601``, ``Y2026``); hardcoding
        it here would duplicate logic that already exists on the type and
        drift from it.
        """
        if not date_range_type or not date_range_type.name_expr:
            return "M{}".format(date_start.strftime("%y%m"))
        try:
            return safe_eval(date_range_type.name_expr, {"date_start": date_start})
        except Exception:  # noqa: BLE001 - a bad name_expr must not block periods
            _logger.warning(
                "Could not evaluate name_expr %r on %s; falling back to M%%y%%m.",
                date_range_type.name_expr,
                date_range_type.display_name,
            )
            return "M{}".format(date_start.strftime("%y%m"))

    def create_period(self, interval=1):
        """Create periods for this fiscal year.

        Args:
            interval: Number of months per period (1 = monthly)
        """
        self.ensure_one()
        if interval <= 0:
            raise ValidationError(_("Period interval must be positive."))

        existing = self.period_ids.filtered(lambda p: p.state == "done")
        if existing:
            raise ValidationError(
                _("Fiscal year '%s' already has closed periods. Cannot recreate.", self.name)
            )

        import calendar

        month_type = self._get_date_range_type("date_range_type_month")
        if not month_type:
            raise ValidationError(
                _(
                    "The Month date range type is missing. It ships with "
                    "account_fiscal_year_vrtl; reinstall the module to restore it."
                )
            )

        current_date = self.date_from
        period_count = 0

        while current_date <= self.date_to:
            month = current_date.month + interval - 1
            year = current_date.year + (month - 1) // 12
            month = ((month - 1) % 12) + 1
            last_day = calendar.monthrange(year, month)[1]
            period_end = current_date.replace(year=year, month=month, day=last_day)

            if period_end > self.date_to:
                period_end = self.date_to

            date_range = self.env["date.range"].create({
                "name": self._date_range_name(month_type, current_date),
                "date_start": current_date,
                "date_end": period_end,
                "company_id": self.company_id.id,
                "type_id": month_type.id,
            })

            self.env["account.period"].create({
                "date_range_id": date_range.id,
                "fiscalyear_id": self.id,
            })

            period_count += 1

            if period_end >= self.date_to:
                break
            next_day = period_end.day
            next_month = period_end.month + 1
            next_year = period_end.year
            if next_month > 12:
                next_month = 1
                next_year += 1
            last_day_next = calendar.monthrange(next_year, next_month)[1]
            current_date = period_end.replace(
                year=next_year, month=next_month,
                day=min(next_day, last_day_next)
            )

        # One account.period.journal per active journal per period, so each
        # journal gets its own closing date (CR period-close-per-journal).
        self.period_ids._create_journal_lines()

        _logger.info(
            "Created %d periods for fiscal year '%s' (%s → %s)",
            period_count, self.name, self.date_from, self.date_to,
        )
        return period_count

    def create_period1(self):
        """Create monthly periods (convenience method)."""
        return self.create_period(interval=1)

    def create_opening_period(self):
        """Create the opening period for this fiscal year.

        The opening period sits on the first day of the fiscal year, start and
        stop on the same date, and is flagged ``special`` so it may overlap the
        first monthly period. It carries the opening balance entry, which then
        has its own date instead of being folded into January.

        Not created by ``create_period`` -- the caller asks for it explicitly.
        Idempotent: returns the existing opening period if there is one.

        The period gets its own date.range.type (allow_overlap=True): date.range
        enforces non-overlap per type, so exempting ``special`` in
        account.period's constraint is not enough -- the Month type would
        reject the overlap one layer down.
        """
        self.ensure_one()
        existing = self.period_ids.filtered(lambda p: p.special)
        if existing:
            return existing[0]

        opening_type = self._get_date_range_type("date_range_type_opening")
        date_range = self.env["date.range"].create({
            "name": _("Opening Period %(year)s", year=self.date_from.year),
            "date_start": self.date_from,
            "date_end": self.date_from,
            "company_id": self.company_id.id,
            "type_id": opening_type.id if opening_type else False,
        })
        period = self.env["account.period"].create({
            "date_range_id": date_range.id,
            "fiscalyear_id": self.id,
            "special": True,
        })
        period._create_journal_lines()
        _logger.info(
            "Created opening period for fiscal year '%s' on %s",
            self.name, self.date_from,
        )
        return period

    def compute_fiscalyear_dates(self, current_date):
        """Get fiscal year dates for a given date.

        Centralized lookup — delegates to OCA's res.company method.
        """
        self.ensure_one()
        return self.company_id.compute_fiscalyear_dates(current_date)
