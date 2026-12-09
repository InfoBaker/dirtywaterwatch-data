"""A caller's request budget at the shared transport (http_fallback.get(request_budget=...), 2026-12-09).

The ECHO readers (Indiana 120, West Virginia 25 requests a run) count each try they start; the transport counts every
further request it sends for that try (each proxy tier's request after a plain 403 or no connection, and each redirect
hop it or Requests follows) and sends none the budget cannot pay for. Without a budget nothing changes. Synthetic
transport only; no live network or real proxy credentials."""
import io

import pytest
import requests
from urllib3.response import HTTPResponse

import common
from test_http_fallback import PLAIN_403, URL, getter, http, response, routes  # noqa: F401 (http is a fixture)

HOST_LINE = 'fallback: agency.example.gov'


@pytest.fixture(autouse=True)
def fresh_lines(monkeypatch):
    """Each test's host line is printed: the process's memory of hosts it printed starts empty."""
    import http_fallback as h
    monkeypatch.setattr(h, '_announced_here', set())


class Budget:
    """The interface the transport reads: take() one request (False when none is left) and spent."""
    def __init__(self, limit, made=1):        # made=1: the caller has taken the request its own try starts with
        self.limit, self.made = limit, made

    @property
    def spent(self):
        return self.made >= self.limit

    def take(self):
        if self.spent:
            return False
        self.made += 1
        return True


def test_each_proxy_try_after_a_plain_403_is_charged(http):
    h, state = http
    direct = response(403, PLAIN_403)
    budget = Budget(3)
    get = getter(direct, response(403, PLAIN_403), response(403, PLAIN_403))
    assert common.http_get(URL, get=get, request_budget=budget) is direct
    assert routes(get) == ['direct', '18888', '18889'] and budget.made == 3
    assert all('request_budget' not in c.kwargs for c in get.call_args_list)    # never passed on to the getter


def test_a_read_through_a_proxy_is_charged_and_the_rest_left(http):
    h, state = http
    budget = Budget(10)
    get = getter(response(403, PLAIN_403), response(body=b'read'))
    assert common.http_get(URL, get=get, request_budget=budget).content == b'read'
    assert routes(get) == ['direct', '18888'] and budget.made == 2


def test_a_budget_spent_between_tiers_stops_them_and_leaves_the_host_to_other_readers(http, capsys):
    h, state = http
    direct = response(403, PLAIN_403)
    budget = Budget(2)
    get = getter(direct, response(403, PLAIN_403), response())
    assert common.http_get(URL, get=get, request_budget=budget) is direct
    assert routes(get) == ['direct', '18888'] and budget.made == 2
    assert capsys.readouterr().out.strip() == (f'{HOST_LINE} plain 403; proxy-datacenter HTTP 403; request budget '
                                               'spent, ended unread')
    # the host's tiers were not all tried: no verdict on it for the run, so a reader without a budget still tries them
    later = getter(response(403, PLAIN_403), response(body=b'read'))
    assert common.http_get(URL, get=later).content == b'read' and routes(later) == ['direct', '18888']


def test_a_budget_spent_at_the_direct_403_engages_no_tier(http, capsys):
    h, state = http
    direct = response(403, PLAIN_403)
    get = getter(direct, response())
    assert common.http_get(URL, get=get, request_budget=Budget(1)) is direct
    assert routes(get) == ['direct']
    assert capsys.readouterr().out.strip() == f'{HOST_LINE} plain 403; not retried (request budget spent)'
    later = getter(response(403, PLAIN_403), response(body=b'read'))
    assert common.http_get(URL, get=later).content == b'read'


def test_no_connection_charges_each_proxy_try(http):
    h, state = http
    budget = Budget(5)
    get = getter(requests.ConnectTimeout(), response(body=b'read'))
    assert common.http_get(URL, get=get, request_budget=budget).content == b'read'
    assert routes(get) == ['direct', '18888'] and budget.made == 2


def test_no_connection_with_the_budget_spent_keeps_the_direct_error(http, capsys):
    h, state = http
    error = requests.ConnectTimeout('synthetic')
    get = getter(error, response())
    with pytest.raises(requests.ConnectTimeout) as raised:
        common.http_get(URL, get=get, request_budget=Budget(1))
    assert raised.value is error and routes(get) == ['direct']
    assert capsys.readouterr().out.strip() == (f'{HOST_LINE} no connection (timeout); request budget spent, ended '
                                               'unread')


def test_no_budget_is_the_transport_as_before(http):
    h, state = http
    get = getter(response(403, PLAIN_403), response(403, PLAIN_403), response(403, PLAIN_403))
    assert common.http_get(URL, get=get, request_budget=None).status_code == 403
    assert routes(get) == ['direct', '18888', '18889']


class Adapter(requests.adapters.BaseAdapter):
    """Requests' own adapter boundary: the answers in order (an exception is raised), each request kept."""
    def __init__(self, *answers):
        self.answers, self.sent = list(answers), []

    def send(self, request, **kwargs):
        self.sent.append(request.url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        code, location = answer
        headers = {'Content-Length': '2', **({'Location': location} if location else {})}
        r = requests.Response()
        r.status_code, r.url, r.request = code, request.url, request
        r.headers.update(headers)
        r.raw = HTTPResponse(body=io.BytesIO(b'ok'), preload_content=False, headers=headers)
        return r

    def close(self):
        pass


@pytest.mark.parametrize('limit,read', [(3, True), (2, False)])
def test_a_proxied_redirect_hop_is_charged(http, monkeypatch, limit, read):
    """Requests' session path (the readers' requests.get): no connection, then the data-centre proxy's 302 and the
    page it points to. Each hop is charged; with one request left the hop is not sent and the direct error stands."""
    h, state = http
    adapter = Adapter(requests.ConnectTimeout(), (302, '/next'), (200, None))
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    budget = Budget(limit)
    if read:
        got = common.http_get(URL, get=requests.Session().get, request_budget=budget)
        assert got.status_code == 200 and len(got.history) == 1
        assert len(adapter.sent) == 3 and budget.made == 3
    else:
        with pytest.raises(requests.ConnectTimeout):
            common.http_get(URL, get=requests.Session().get, request_budget=budget)
        assert len(adapter.sent) == 2 and budget.made == 2


@pytest.mark.parametrize('proxies', [True, False])
def test_a_direct_redirect_hop_is_charged(http, monkeypatch, proxies):
    """Requests follows a direct read's redirect itself: the hop is charged as it is sent, and with none left it is
    not sent (the read fails with the transport's bounded error)."""
    h, state = http
    if not proxies:
        monkeypatch.delenv('WEBSHARE_API')
    adapter = Adapter((302, '/next'), (200, None))
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    budget = Budget(2)
    got = common.http_get(URL, get=requests.Session().get, request_budget=budget)
    assert got.status_code == 200 and len(adapter.sent) == 2 and budget.made == 2
    adapter = Adapter((302, '/next'), (200, None))
    budget = Budget(1)
    with pytest.raises(h.RequestBudgetSpent, match='request budget spent at agency.example.gov'):
        common.http_get(URL, get=requests.Session().get, request_budget=budget)
    assert len(adapter.sent) == 1 and budget.made == 1


# ------------------------------------------------------------------ the residential tier (an allow-listed host)

from test_http_fallback_residential import PDF_URL, lines, refused, res  # noqa: E402,F401 (res is a fixture)

PDF_LINE = 'fallback: www.tn.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; '


def _read_later(h):
    """A read of the host without a budget after the budget's run: its tiers, the residential one too, are tried."""
    get = getter(*refused(), response(body=b'%PDF-1.7 list', url=PDF_URL))
    assert common.http_get(PDF_URL, get=get, source_id='tn-test').content == b'%PDF-1.7 list'
    return routes(get)


def test_a_budget_the_other_tiers_spent_leaves_the_residential_tier_alone(res, capsys):
    h, state = res
    direct, *tiers = refused()
    get = getter(direct, *tiers, response(body=b'%PDF-1.7 list', url=PDF_URL))
    budget = Budget(3)
    assert common.http_get(PDF_URL, get=get, source_id='tn-test', request_budget=budget) is direct
    assert routes(get) == ['direct', '18888', '18889'] and budget.made == 3
    assert lines(capsys) == [PDF_LINE + 'request budget spent, ended unread']
    assert _read_later(h) == ['direct', '18888', '18889', '80']


def test_the_residential_tier_starts_no_session_the_budget_cannot_pay_for(res, monkeypatch, capsys):
    h, state = res
    pauses = []
    monkeypatch.setattr(h.time, 'sleep', lambda s: pauses.append(s))
    direct, *tiers = refused()
    get = getter(direct, *tiers, requests.ConnectTimeout(), requests.ConnectTimeout(), response(url=PDF_URL))
    budget = Budget(5)
    assert common.http_get(PDF_URL, get=get, source_id='tn-test', request_budget=budget) is direct
    assert routes(get) == ['direct', '18888', '18889', '80', '80'] and budget.made == 5
    assert pauses == [2, 2, 2, 2]               # before each proxy request: none for a session not started
    [line] = lines(capsys)
    assert line.startswith(PDF_LINE + 'proxy-residential no connection (timeout) x2, then request budget spent; '
                                      'request budget spent, ended unread; residential ')
    assert _read_later(h)[-1] == '80'


def test_a_residential_redirect_hop_the_budget_cannot_pay_for_ends_the_read(res, capsys):
    h, state = res
    direct, *tiers = refused()
    hop = response(302, b'', {'Location': '/next.pdf'}, url=PDF_URL)
    get = getter(direct, *tiers, hop, response(url=PDF_URL))
    budget = Budget(4)
    assert common.http_get(PDF_URL, get=get, source_id='tn-test', request_budget=budget) is direct
    assert routes(get) == ['direct', '18888', '18889', '80'] and budget.made == 4
    [line] = lines(capsys)
    assert line.startswith(PDF_LINE + 'proxy-residential request budget spent; request budget spent, ended unread')
    assert _read_later(h)[-1] == '80'          # no verdict on the host: its tiers are tried again


def test_a_budget_lasts_only_its_own_read(http):
    """The budget is the read's: once get returns or raises, the next read of the process has none."""
    import http_fallback as h
    get = getter(response(403, PLAIN_403))
    common.http_get(URL, get=get, request_budget=Budget(1))
    assert h._request_budget.get() is None
    with pytest.raises(requests.ConnectTimeout):
        common.http_get(URL, get=getter(requests.ConnectTimeout()), request_budget=Budget(1))
    assert h._request_budget.get() is None
