import math

from guild.core.navigation_graph import NavigationGraph
from guild.core.session import SessionPage, SessionSnapshot, cleaned, safe_url, snapshot_of

def page(page_id, parent_id=None, url="https://a.com", title="", x=0.0, y=0.0, order=None):
    return SessionPage(page_id, parent_id, url, title, x, y, page_id if order is None else order)

def test_snapshot_captures_structure_positions_and_active_page():
    graph = NavigationGraph()
    root = graph.create(url="https://a.com", title="A")
    child = graph.create(parent_id=root.id, url="https://b.com", title="B", activate=False)
    graph.move(child.id, 12.5, -7.0)
    snapshot = snapshot_of(graph)
    assert snapshot.active_id == root.id
    assert [(p.page_id, p.parent_id, p.url, p.title, p.order) for p in snapshot.pages] == [
        (root.id, None, "https://a.com", "A", root.order),
        (child.id, root.id, "https://b.com", "B", child.order),
    ]
    assert (snapshot.pages[1].x, snapshot.pages[1].y) == (12.5, -7.0)

def test_safe_url_keeps_browsable_addresses():
    for url in ("about:blank", "http://a.com/x", "https://a.com", "file:///tmp/a.html", "HTTPS://A.COM"):
        assert safe_url(url) == url

def test_safe_url_keeps_the_source_of_browsable_addresses():
    for url in ("view-source:https://a.com", "view-source:http://a.com/x", "view-source:file:///tmp/a.html", "VIEW-SOURCE:HTTPS://A.COM"):
        assert safe_url(url) == url

def test_safe_url_replaces_the_source_of_anything_else_with_a_blank_page():
    for url in (
        "view-source:javascript:alert(1)",
        "view-source:data:text/html,<b>x</b>",
        "view-source:view-source:https://a.com",
        "view-source:about:blank",
        "view-source:chrome://gpu",
        "view-source:",
        "view-source:a.com",
        "view-source:http://[::1",
    ):
        assert safe_url(url) == "about:blank"

def test_safe_url_replaces_everything_else_with_a_blank_page():
    for url in ("javascript:alert(1)", "data:text/html,<b>x</b>", "", "a.com", "http://[::1"):
        assert safe_url(url) == "about:blank"
    assert safe_url(None) == "about:blank"

def test_cleaned_returns_nothing_for_an_empty_session():
    assert cleaned([], 1) is None

def test_cleaned_keeps_a_valid_session_unchanged():
    pages = [page(1, None, title="A", x=1.0, y=2.0), page(2, 1, "https://b.com", "B", 3.0, 4.0)]
    assert cleaned(pages, 2) == SessionSnapshot(tuple(pages), 2)

def test_cleaned_detaches_pages_whose_parent_is_missing_or_themselves():
    result = cleaned([page(1, 99), page(2, 2), page(3, 1)], 1)
    parents = {p.page_id: p.parent_id for p in result.pages}
    assert parents == {1: None, 2: None, 3: 1}

def test_cleaned_breaks_parent_cycles_without_losing_pages():
    result = cleaned([page(1, 2), page(2, 1), page(3, 2)], 1)
    assert {p.page_id for p in result.pages} == {1, 2, 3}
    parents = {p.page_id: p.parent_id for p in result.pages}
    for start in parents:
        seen, current = set(), start
        while current is not None:
            assert current not in seen
            seen.add(current)
            current = parents[current]

def test_cleaned_picks_the_first_created_page_when_the_active_one_is_unknown():
    assert cleaned([page(5, order=2), page(7, order=1)], 99).active_id == 7
    assert cleaned([page(5, order=2), page(7, order=1)], None).active_id == 7

def test_cleaned_drops_duplicated_ids_and_orders_by_creation():
    result = cleaned([page(2, order=2, url="https://b.com"), page(1, order=1), page(2, order=3, url="https://dup.com")], 1)
    assert [p.page_id for p in result.pages] == [1, 2]
    assert result.pages[1].url == "https://b.com"

def test_cleaned_sanitizes_urls_and_coordinates():
    result = cleaned([page(1, url="javascript:alert(1)", x=math.nan, y=math.inf)], 1)
    assert result.pages[0].url == "about:blank"
    assert (result.pages[0].x, result.pages[0].y) == (0.0, 0.0)
