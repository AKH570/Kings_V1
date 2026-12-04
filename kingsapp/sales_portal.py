"""Read the ValuePLUS daily report using its ASP.NET login and date form."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener

from django.conf import settings

BASE_URL = 'http://163.47.145.21:8585/'
DATE_FIELD = 'ctl00$MainContent$txtFromDate'
USER_FIELD = 'ctl00$MainContent$txtUserName'
PASSWORD_FIELD = 'ctl00$MainContent$txtPassword'
HEADERS = ['Branch', 'Actual Sales', 'Customer Order', 'Cash Amount']


class PortalError(Exception):
    """A safe, user-facing message; never include credentials or response HTML."""


class SameOriginRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl)[:2] != urlsplit(BASE_URL)[:2]:
            raise PortalError('The sales portal redirected to an unexpected address.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class PortalPage(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.fields = {}
        self.signed_in = False
        self.rows = []
        self.table_depth = 0
        self.row = None
        self.cell = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('id') == 'lbSignOut':
            self.signed_in = True
        if tag == 'input' and attrs.get('name'):
            if attrs.get('type', 'text') in ('hidden', 'text', 'password'):
                self.fields[attrs['name']] = attrs.get('value', '')
        if tag == 'table':
            if self.table_depth or attrs.get('id') == 'MainContent_OrderDetails':
                self.table_depth += 1
        if self.table_depth == 1:
            if tag == 'tr':
                self.row = []
            elif tag in ('td', 'th'):
                self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if self.table_depth == 1:
            if tag in ('td', 'th') and self.cell is not None:
                self.row.append(' '.join(''.join(self.cell).split()))
                self.cell = None
            elif tag == 'tr' and self.row is not None:
                self.rows.append(self.row)
                self.row = None
        if tag == 'table' and self.table_depth:
            self.table_depth -= 1


def parse_report(page, report_date):
    if USER_FIELD in page.fields:
        raise PortalError('The sales portal session expired. Please try again.')
    try:
        source_date = datetime.strptime(page.fields[DATE_FIELD], '%d/%m/%Y').date()
    except (KeyError, ValueError):
        raise PortalError('The portal did not return a valid report date.') from None
    if source_date != report_date:
        raise PortalError('The portal returned a different report date. Please try again.')
    if not page.rows or page.rows[0] != HEADERS:
        raise PortalError('The portal report is unavailable or its format has changed.')
    rows = []
    for cells in page.rows[1:]:
        if len(cells) != 4 or not cells[0]:
            raise PortalError('The portal returned an incomplete sales row.')
        values = []
        for cell in cells[1:]:
            try:
                value = Decimal(cell.replace(',', ''))
                if not value.is_finite():
                    raise InvalidOperation
                values.append(format(value, '.2f'))
            except (InvalidOperation, ValueError):
                raise PortalError('The portal returned an invalid sales amount.') from None
        rows.append(dict(zip(('branch', 'actual_sales', 'customer_order', 'cash_amount'), [cells[0], *values])))
    if not rows:
        raise PortalError('The portal returned no sales rows for this date.')
    return {'date': source_date.isoformat(), 'rows': rows}


class PortalClient:
    def __init__(self):
        self.opener = build_opener(SameOriginRedirect(), HTTPCookieProcessor(CookieJar()))

    def request(self, path, fields=None):
        data = urlencode(fields).encode('utf-8') if fields is not None else None
        request = Request(BASE_URL + path, data=data)
        try:
            with self.opener.open(request, timeout=12) as response:
                body = response.read(2_000_001)
                if len(body) > 2_000_000:
                    raise PortalError('The sales portal response is too large.')
                return PortalPage(body.decode('utf-8', errors='replace'))
        except (URLError, TimeoutError, OSError):
            raise PortalError('The sales portal could not be reached. Please try again shortly.') from None

    def fetch(self, report_date):
        username = settings.SALES_PORTAL_USERNAME
        password = settings.SALES_PORTAL_PASSWORD
        if not username or not password:
            raise PortalError('Sales portal credentials have not been configured on the server.')
        page = self.request('default.aspx')
        if USER_FIELD not in page.fields or '__VIEWSTATE' not in page.fields:
            raise PortalError('The sales portal login form has changed or is unavailable.')
        fields = page.fields.copy()
        fields.update({USER_FIELD: username, PASSWORD_FIELD: password,
                       'ctl00$MainContent$btnlogin': 'Log In'})
        page = self.request('default.aspx', fields)
        if not page.signed_in or USER_FIELD in page.fields:
            raise PortalError('The sales portal rejected the configured login.')
        page = self.request('inboxdailysales.aspx')
        if DATE_FIELD not in page.fields:
            raise PortalError('The daily sales report is unavailable for this portal account.')
        fields = page.fields.copy()
        fields.update({DATE_FIELD: report_date.strftime('%d/%m/%Y'),
                       'ctl00$MainContent$btnLoad': 'Load'})
        return parse_report(self.request('inboxdailysales.aspx', fields), report_date)
