"""Account Fiscal Year model — inherits OCA's account.fiscal.year."""

import logging
from datetime import date, timedelta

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

    def _get_or_create_date_range(self, date_range_type, date_start, date_end):
        """Reuse an existing date range, or create it.

        date.range enforces UNIQUE(name, company_id) per type and rejects
        overlapping ranges of the same type, so a plain create() fails when
        the range already exists -- which happens whenever periods are
        regenerated, or when another module (l10n_se_date_ranges, a cron, a
        manual entry) has already made the month.

        Look the range up by name, start and end first. Same three values
        means it is the same month; anything else is a different range and
        must not be reused.
        """
        name = self._date_range_name(date_range_type, date_start)
        # The unique constraint is (name, type_id, company_id) -- not the
        # dates. So the name is what identifies the range, and a range with
        # the same name but other dates cannot be created at all. Look it up
        # by name and reuse it; warn when the dates differ, because that means
        # someone else defined the month differently.
        existing = self.env["date.range"].search([
            ("name", "=", name),
            ("company_id", "=", self.company_id.id),
            ("type_id", "=", date_range_type.id),
        ], limit=1)
        if existing:
            if existing.date_start != date_start or existing.date_end != date_end:
                _logger.warning(
                    "Date range '%s' already exists with %s → %s, but the "
                    "fiscal year wants %s → %s. Reusing the existing one.",
                    name, existing.date_start, existing.date_end,
                    date_start, date_end,
                )
            else:
                _logger.info(
                    "Reusing date range '%s' (%s → %s) for fiscal year '%s'",
                    name, date_start, date_end, self.name,
                )
            return existing

        return self.env["date.range"].create({
            "name": name,
            "date_start": date_start,
            "date_end": date_end,
            "company_id": self.company_id.id,
            "type_id": date_range_type.id,
        })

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

        # Periods that already exist are skipped, not recreated: re-running
        # create_period must be safe. Without this the loop would try to make
        # a second account.period for the same dates and hit the overlap
        # constraint.
        already = self.period_ids.filtered(lambda p: not p.special)
        if already:
            _logger.info(
                "Fiscal year '%s' already has %d periods; skipping them.",
                self.name, len(already),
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

        period_count = 0

        # Walk month by month from the fiscal year's first day. Each period
        # runs from the first day of its first month to the last day of its
        # last month -- never from the previous period's end, which is what
        # made February a single day (31 Jan + 1 month = 28 Feb, then the
        # next period started on the 28th).
        cursor = self.date_from
        while cursor <= self.date_to:
            # First day of the month the cursor is in, clamped to the fiscal
            # year's start so a mid-month date_from still begins correctly.
            period_start = max(
                cursor.replace(day=1), self.date_from)
            # Last month of this period, `interval` months on.
            end_month = period_start.month + interval - 1
            end_year = period_start.year + (end_month - 1) // 12
            end_month = ((end_month - 1) % 12) + 1
            last_day = calendar.monthrange(end_year, end_month)[1]
            period_end = date(end_year, end_month, last_day)
            if period_end > self.date_to:
                period_end = self.date_to

            date_range = self._get_or_create_date_range(
                month_type, period_start, period_end)

            # Skip a month that already has a period in this fiscal year.
            covered = already.filtered(
                lambda p, ds=period_start: p.date_start == ds)
            if not covered:
                self.env["account.period"].create({
                    "date_range_id": date_range.id,
                    "fiscalyear_id": self.id,
                })
                period_count += 1

            if period_end >= self.date_to:
                break
            # Next period starts the day after this one ends.
            cursor = period_end + timedelta(days=1)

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
        opening_name = _("Opening Period %(year)s", year=self.date_from.year)
        # Reuse an existing opening range: the same name, start and end means
        # it is the same opening period, and create() would fail on the
        # unique constraint.
        date_range = self.env["date.range"].search([
            ("name", "=", opening_name),
            ("date_start", "=", self.date_from),
            ("date_end", "=", self.date_from),
            ("company_id", "=", self.company_id.id),
        ], limit=1)
        if not date_range:
            date_range = self.env["date.range"].create({
                "name": opening_name,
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
