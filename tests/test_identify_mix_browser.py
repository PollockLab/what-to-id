"""The national All needing ID list takes its records in turn from each 6 degree cell."""

import numpy as np
import pytest

from what_to_id import page_identify

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from .embeddings_fixture import pool_frame

browser = eb.browser


@pytest.fixture(scope="module")
def national(tmp_path_factory):
    pytest.importorskip("pyarrow")
    ids = np.arange(1000, 1060)  # the 40 newest are in BC, 10 each in Manitoba and Quebec
    frame = pool_frame(ids)
    frame["lon"] = np.repeat([-70.0, -100.0, -123.0], [10, 10, 40])
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "PLACE_ID", 6712)
        score = np.zeros(len(ids), dtype="float32")
        server, pts = ib.serve(tmp_path_factory.mktemp("national-site"), frame, score)
    yield f"http://127.0.0.1:{server.server_port}", pts
    server.shutdown()


def test_the_national_default_list_spans_the_country_not_the_busiest_province(browser, national):
    base, pts = national
    page = ib.open_identify(browser, base, "#lvl=all")
    page.wait_for_function("__identify.total()[6] > 0")
    got = page.evaluate("__identify.view()[6]")
    lon = dict(zip(pts["id"], pts["lon"].round(0), strict=True))
    assert [round(lon[i]) for i in got[:3]] == [-123, -100, -70]  # one from each, BC's newest first
    assert got[0] == 1059 and got[1] == 1019 and got[2] == 1009
    assert got[3:6] == [1058, 1018, 1008]  # newest first inside a cell
    assert sorted(got) == sorted(pts["id"].tolist())
    assert page.errors == []
