import base64
import logging
import uuid
from datetime import datetime, timedelta, timezone

import jwt as pyjwt
import requests
from odoo import _, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


class ResCompany(models.Model):
    """Enable Banking API credentials — one set per company.

    The credentials used to live on res.partner behind a checkbox
    (`is_enable_banking_api`). That made them a contact question instead of a
    company setting: two companies in one database could not have different
    keys, and the person looking for the setting ended up in a contact card.
    The company is the right owner — it already owns the books.
    """

    _inherit = "res.company"

    enable_banking_api_url = fields.Char(
        "API URL", default="https://api.enablebanking.com"
    )
    enable_banking_application_id = fields.Char("Application ID")
    enable_banking_redirect_url = fields.Char(
        "Redirect URL",
        help="Must be one of the redirect URLs registered on the Enable Banking "
             "application. Leave empty to use the first one returned by the API.",
    )
    enable_banking_private_key = fields.Binary("Private Key (.pem)", attachment=True)
    enable_banking_private_key_filename = fields.Char("Private Key Filename")

    def request_essentials(self):
        """Return (api_url, private_key, application_id, base_headers).

        Raises UserError when a required credential is missing — the sync must
        stop with a message that says what to fill in, not fail with a
        traceback halfway through.
        """
        self.ensure_one()
        api_url = self.enable_banking_api_url
        application_id = self.enable_banking_application_id

        if not api_url:
            raise UserError(
                _("Set the Enable Banking API URL on %s.", self.display_name)
            )
        if not application_id:
            raise UserError(
                _("Set the Enable Banking Application ID on %s.", self.display_name)
            )
        if not self.enable_banking_private_key:
            raise UserError(_("Please upload a private key (.pem) file."))

        private_key = base64.b64decode(self.enable_banking_private_key).decode("utf-8")

        iat = int(datetime.now().timestamp())
        jwt_body = {
            "iss": "enablebanking.com",
            "aud": "api.enablebanking.com",
            "iat": iat,
            "exp": iat + 3600,
        }
        jwt = pyjwt.encode(
            jwt_body,
            private_key,
            algorithm="RS256",
            headers={"kid": application_id},
        )
        try:
            base_headers = {"Authorization": f"Bearer {jwt.decode('utf-8')}"}
        except AttributeError:
            base_headers = {"Authorization": f"Bearer {jwt}"}
        return api_url, private_key, application_id, base_headers

    def action_sync_transactions_with_enable_banking(self, bank_id):
        api_url, private_key, application_id, base_headers = self.request_essentials()
        auth_url = self.auth_request(bank_id, api_url=api_url, base_headers=base_headers)
        return auth_url

    def _request_application_details(self, api_url=None, base_headers=None):
        if not base_headers:
            api_url, private_key, application_id, base_headers = self.request_essentials()
        response = requests.get(f"{api_url}/application", headers=base_headers, timeout=30)
        try:
            application_resp = response.json()
        except ValueError:
            raise ValidationError(
                _(
                    "Enable Banking returned a non-JSON answer (%(status)s): %(body)s",
                    status=response.status_code,
                    body=response.text[:500],
                )
            )
        if response.status_code != 200:
            raise ValidationError(
                application_resp.get("message")
                or _("Enable Banking error %s", response.status_code)
            )
        return application_resp

    def _resolve_redirect_url(self, app):
        """Pick the redirect URL to use for the /auth call.

        The company field wins when set; otherwise fall back to the first URL
        registered on the Enable Banking application. The previous code always
        used the application's first URL and ignored the field entirely, so a
        configured value could silently disagree with what was sent.
        """
        self.ensure_one()
        if self.enable_banking_redirect_url:
            return self.enable_banking_redirect_url
        registered = app.get("redirect_urls") or []
        if not registered:
            raise ValidationError(
                _(
                    "No redirect URL registered on the Enable Banking application. "
                    "Set 'Redirect URL' on %s.",
                    self.display_name,
                )
            )
        return registered[0]

    def auth_request(self, bank_id=None, app=None, api_url=None, base_headers=None):
        self.ensure_one()
        if not app:
            app = self._request_application_details(api_url, base_headers)
        if app.get("code") == 401:
            raise ValidationError(app.get("message"))
        if not bank_id.country:
            raise ValidationError(
                _(
                    "Set a country on the bank %s — Enable Banking needs it to "
                    "pick the ASPSP.",
                    bank_id.display_name,
                )
            )
        body = {
            "access": {
                "valid_until": (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
            },
            "aspsp": {"name": bank_id.name, "country": bank_id.country.code},
            "state": str(uuid.uuid4()),
            "redirect_url": self._resolve_redirect_url(app),
            "psu_type": "business",
        }
        response = requests.post(
            f"{api_url}/auth", json=body, headers=base_headers, timeout=30
        )
        try:
            auth_resp = response.json()
        except ValueError:
            raise ValidationError(
                _(
                    "Enable Banking returned a non-JSON answer (%(status)s): %(body)s",
                    status=response.status_code,
                    body=response.text[:500],
                )
            )
        return auth_resp
