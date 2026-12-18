# -*- coding: utf-8 -*-
# Copyright (C) 2026- Vertel Sverige AB
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

"""Håll valfria menyer på rätt plats i trädet.

Den här modulen byter namn på core-roten `account.menu_finance` på plats (se
`migrations/18.0.1.0.2/post-migrate.py`). Trädet under roten är alltså cores
eget: Dashboard, Customers, Vendors, Accounting, Assets, Reporting,
Configuration.

En meny som en modul hänger direkt under roten blir en EGEN toppmeny i
Accounting-appen, jämte Dashboard och Customers. Vissa sådana menyer hör hemma
inne i trädet i stället: kreditkontroll under Customers, Enable Banking-
betalningar under Vendors. Den här filen flyttar dem dit, och larmar om någon
har lämnat en annan meny direkt på roten.

Menyerna från *valfria* moduler kan inte flyttas i XML: en
`<record id="annan_modul.xmlid">` går genom `_test_xml_id()`, som kräver att
modulen i xmlid:et är installerad. `account_credit_control` och
`account_enablebanking` är valfria (båda är oinstallerade i produktion), så en
sådan rad gjorde modulen omöjlig att uppgradera:

    AssertionError: The ID "account_credit_control.base_credit_control_menu"
    refers to an uninstalled module

De hängs därför om här i stället — `OPTIONAL_MENUS` nedan. En meny som inte
finns hoppas över utan vidare. Var och en hängs under sin egen förälder inne i
trädet (Customers respektive Vendors), inte under roten: en meny direkt under
roten blir en egen toppmeny jämte Dashboard och Customers.

Begränsning: hooken körs vid installation av den här modulen (post_init)
eller när den uppgraderas (migrationen i migrations/18.0.1.0.11).
Installerar man en annan modul senare kan den fortfarande hamna fel utan
larm — kör `check_hidden_root_menus` manuellt (eller läs menyträdet) efter
sådana installationer.
"""

import logging

from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)

# Menyerna som medvetet hänger direkt under roten (account.menu_finance).
# Allt annat där är en felplacering — en meny direkt på roten blir en egen
# toppmeny i appen.
REPARENTED = [
    "account.menu_board_journal_1",
    "account.menu_finance_receivables",
    "account.menu_finance_payables",
    "account.menu_finance_entries",
    "account.menu_finance_reports",
    "account.menu_finance_configuration",
    # OCA account_asset_management declares Assets under account.menu_finance.
    # It is one of the app's own groups, so it belongs on the root like the
    # five above.
    "account_asset_management.menu_finance_assets",
]

# Menyer från moduler som kan vara oinstallerade. De kan inte nämnas i en
# XML-datafil (se modulens docstring), så de hängs om här. Saknas modulen är
# xmlid:et bara tomt och menyn hoppas över.
#
# VARJE MENY HAR EN FÖRÄLDER — inte roten.
#
# De hängde tidigare direkt under den egna roten (menu_accounting), vilket
# gjorde dem till egna toppmenyer i Accounting-appen, i klass med Dashboard och
# Customers. Det är fel: de hör hemma INNE i trädet. Var och en pekar därför ut
# sin förälder nedan. Föräldern är en core-meny (account.*) och finns alltid.
#
#   credit_control  -> account.menu_finance_receivables (Customers) — kredit-
#                      kontroll handlar om kundfordringar.
#   enable_banking  -> account.menu_finance_payables (Vendors) — betalnings-
#                      ordern hör till leverantörsbetalningarna.
#
# Saknas föräldern (ovanligt — den kommer från core) hoppas menyn över i
# stället för att hamna löst i trädet.
OPTIONAL_MENUS = {
    "account_credit_control.base_credit_control_menu": {
        "parent": "account.menu_finance_receivables",
        "sequence": 4,
    },
    "account_enablebanking.menu_enable_banking_payment": {
        "parent": "account.menu_finance_payables",
        # 22: account_payment_order deklarerar sina outbound-menyer med 21,
        # och hr_expense sina med 22. Vi lägger oss mellan: Payment Orders
        # (21), Enable Banking Payments (22), Employee Expenses (23).
        "sequence": 22,
    },
    # hr_expense deklarerar Employee Expenses med sequence 22, samma som
    # Enable Banking Payments. Den flyttas ett steg för att ge plats.
    "hr_expense.menu_hr_expense_account_employee_expenses": {
        "parent": "account.menu_finance_payables",
        "sequence": 23,
    },
    # l10n_se_demo_company deklarerar "Demo data" direkt under
    # account.menu_finance_configuration, jämte grupp-mapparna (Banker, SIE,
    # Intrastat, …) — en ensam action-rad i mapplistan. Den hör hemma i en
    # mapp, som "Lägg till ett bankkonto" ligger under "Banker".
    # Mappen (account_accountant_ce.menu_accountant_demo_data) skapas i
    # data/account_accountant_data.xml; hit hör bara flytten.
    "l10n_se_demo_company.menu_demo_data": {
        "parent": "account_accountant_ce.menu_accountant_demo_data",
        "sequence": 10,
    },
}


def _xmlid_to_id(cr, xmlid):
    """Slå upp en meny via xmlid med rå SQL. None om den inte finns."""
    module, name = xmlid.split(".", 1)
    cr.execute(
        "SELECT res_id FROM ir_model_data "
        "WHERE model = %s AND module = %s AND name = %s",
        ("ir.ui.menu", module, name),
    )
    row = cr.fetchone()
    return row[0] if row else None


def reparent_optional_menus(cr):
    """Häng om menyer från valfria moduler till rätt förälder i trädet.

    Rå SQL: funktionen kallas från post_init_hook och från
    migrations/18.0.1.0.12/post-migrate.py. Ett ORM-försök på ir.ui.menu
    kan falla på KeyError om registret inte är laddat — se
    check_hidden_root_menus, samma skäl.

    ⚠ parent_path måste räknas om: ir.ui.menu använder `_parent_store`, och
    `child_of` slår upp på parent_path (LIKE '%/<id>/%'), inte på parent_id.
    En rå UPDATE som bara sätter parent_id lämnar spöket kvar i parent_path —
    mätt 2026-12-17: efter den manuella flytten av 176 menyer från rot 908
    stod parent_path kvar som 908/158/, 908/159/ …, meny-appen fick
    children: [] och actionID: False, och klick på Bokföring gjorde inget.
    Därför kör vi _recompute_parent_paths() varje gång något flyttades.

    Sequence sätts också: modulens egen sequence är skriven för att menyn
    stod direkt under roten. `account_payment_order` deklarerar
    account_payment_order_outbound_menu med sequence 21 och `hr_expense`
    sina Employee Expenses med 22, så en meny som ska ligga direkt efter
    Payment Orders måste flyttas undan därifrån — annars krockar de två på
    samma nummer beroende på vilken modul som uppgraderades sist.

    Idempotent: en meny som redan ligger rätt skrivs inte. En meny vars modul
    inte är installerad finns inte i ir_model_data och hoppas över. En meny vars
    förälder inte finns hoppas också över — hellre osynlig än löst i trädet.
    """
    moved = []
    for xmlid, spec in OPTIONAL_MENUS.items():
        menu_id = _xmlid_to_id(cr, xmlid)
        if not menu_id:
            continue  # modulen är inte installerad
        parent_id = _xmlid_to_id(cr, spec["parent"])
        if not parent_id:
            _logger.warning(
                "account_accountant_ce: parent %s missing, leaving %s alone",
                spec["parent"], xmlid)
            continue
        cr.execute(
            "UPDATE ir_ui_menu SET parent_id = %s, sequence = %s "
            "WHERE id = %s "
            "AND (parent_id IS DISTINCT FROM %s OR sequence IS DISTINCT FROM %s)",
            (parent_id, spec["sequence"], menu_id, parent_id, spec["sequence"]),
        )
        if cr.rowcount:
            moved.append(xmlid)

    if moved:
        _recompute_parent_paths(cr)
        _logger.info(
            "account_accountant_ce: reparented optional menus: %s",
            ", ".join(moved))
    return moved


def _recompute_parent_paths(cr):
    """Räkna om ir.ui.menu.parent_path efter en rå parent_id-ändring.

    ir.ui.menu har `_parent_store` och `child_of` matchar mot parent_path.
    En rå UPDATE som bara sätter parent_id lämnar den gamla sökvägen kvar —
    då hittar varken menyträdet eller behörighetsfiltret menyn, och appen
    blir tom (children: [], actionID: False → selectMenu returnerar tyst).

    Odoo gör detta själv via `_parent_store_compute()` (odoo/models.py).
    Den kräver ett register — därför anropas den bara när något faktiskt
    flyttades (sällan).
    """
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    env["ir.ui.menu"]._parent_store_compute()


def check_hidden_root_menus(env):
    """Logga en varning per meny som ligger direkt på roten.

    En meny direkt under `account.menu_finance` blir en egen toppmeny i
    Accounting-appen, jämte Dashboard och Customers. Bara de fem core-grupperna
    (och dashboarden) hör hemma där — se REPARENTED.
    """
    root = env.ref("account.menu_finance", raise_if_not_found=False)
    if not root:
        return []

    allowed_ids = set()
    for xmlid in REPARENTED:
        menu = env.ref(xmlid, raise_if_not_found=False)
        if menu:
            allowed_ids.add(menu.id)

    # Rå SQL, inte ORM: post_load körs innan registret är fyllt, så
    # env["ir.ui.menu"].search() returnerar tomt här.
    cr = env.cr
    query = "SELECT id FROM ir_ui_menu WHERE parent_id = %s"
    params = [root.id]
    if allowed_ids:
        query += " AND id NOT IN %s"
        params.append(tuple(allowed_ids))
    cr.execute(query, params)
    stray_ids = [row[0] for row in cr.fetchall()]
    if not stray_ids:
        return []

    # Rå SQL även för xmlid och namn. `menu.get_external_id()` går via
    # ir.model.data.model, och det fältet är inte registrerat ännu när
    # post_load körs:
    #   ValueError: Invalid field ir.model.data.model in leaf
    # Följden var att hela kontrollen kastade och fångades av
    # `except Exception` i anroparen — varningen uteblev alltså helt,
    # vilket är värre än att inte ha någon kontroll.
    cr.execute(
        "SELECT res_id, module, name FROM ir_model_data "
        "WHERE model = %s AND res_id IN %s",
        ("ir.ui.menu", tuple(stray_ids)),
    )
    xmlids = {row[0]: "%s.%s" % (row[1], row[2]) for row in cr.fetchall()}

    # Menynamnet är jsonb i Odoo 18 — läs det som text, inte via ORM.
    cr.execute(
        "SELECT id, name->>'en_US' FROM ir_ui_menu WHERE id IN %s",
        (tuple(stray_ids),),
    )
    names = dict(cr.fetchall())

    for menu_id in stray_ids:
        _logger.warning(
            "account_accountant_ce: menu %s ('%s') hangs directly under "
            "account.menu_finance and becomes a top-level entry alongside "
            "Dashboard and Customers. Parent it under "
            "account.menu_finance_reports (reports) or "
            "account.menu_finance_receivables (customer follow-up) instead.",
            xmlids.get(menu_id) or "ir.ui.menu,%s" % menu_id,
            names.get(menu_id),
        )
    return stray_ids


def post_init_hook(env_or_cr, registry=None):
    """Häng om valfria menyer och kör kontrollen efter nyinstallation.

    Odoo 18 anropar bara `pre_init_hook`, `post_init_hook` och
    `uninstall_hook` — `post_load_hook` togs bort efter Odoo 15 och fanns
    aldrig i den här serien (se `odoo/modules/loading.py`). Vid uppgradering
    körs i stället `migrations/18.0.1.0.11/post-migrate.py`.
    """
    if registry is not None:
        # Odoo 17-serie signatur (cr, registry) — behåll för bakåtkompatibilitet.
        env = api.Environment(env_or_cr, SUPERUSER_ID, {})
    else:
        env = env_or_cr
    reparent_optional_menus(env.cr)
    check_hidden_root_menus(env)
    load_contract_settings_view(env)


def load_contract_settings_view(env):
    """Ladda avtals-blocket i Inställningar — bara om contract finns.

    Vyn `res_config_settings_view_form_contract` innehåller en
    <xpath expr="//block[@name='contract']"> mot OCA/contract:s vy. contract är
    en VALFRI modul (klonad, inte installerad), så vyn får inte stå i
    manifestets `data:` — då fäller xpath:en hela modulen:

        Element '<xpath expr="//block[@name='contract']">' cannot be located
        in parent view

    Samma princip som OPTIONAL_MENUS: en xmlid från en modul som inte är
    installerad får aldrig stå i data. Här laddas vyn i stället med
    `_load_records`, som körs efter att modulens data är på plats.

    Idempotent: vyn har ett xmlid, så en andra körning uppdaterar samma rad.
    """
    if not env["ir.module.module"].search_count(
            [("name", "=", "contract"), ("state", "=", "installed")]):
        return False
    contract_view = env.ref("contract.res_config_settings_view_form",
                            raise_if_not_found=False)
    if not contract_view:
        # contract är installerad men vyn finns inte (annan version av OCA/contract).
        _logger.warning(
            "account_accountant_ce: contract is installed but its settings "
            "view is missing — the contract block is left out")
        return False
    env["ir.ui.view"]._load_records([{
        "xml_id": "account_accountant_ce.res_config_settings_view_form_contract",
        "values": {
            "name": "res.config.settings.view.form.inherit.account.accountant.ce.contract",
            "model": "res.config.settings",
            "inherit_id": "account.res_config_settings_view_form",
            "arch": _contract_settings_arch(),
        },
    }], update=True)
    return True


def _contract_settings_arch():
    """Arch för avtals-blocket — samma innehåll som den gamla xpath:en."""
    return (
        '<data>'
        '<xpath expr="//block[@name=\'contract\']" position="inside">'
        '<setting id="contract_line_successor_setting"'
        ' string="New Line on Renewal"'
        ' help="Create a new contract line on renewal and link it to the'
        ' original as successor, instead of extending the end date.">'
        '<field name="module_contract_line_successor"/>'
        '</setting>'
        '</xpath>'
        '</data>'
    )
