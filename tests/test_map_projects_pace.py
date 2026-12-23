"""The project lists' requests: spaced, counted against a run's budget and stopped cleanly, and
map.yml's national step that relies on it. Then what the page says about the lists' age."""

import gzip
import json
import runpy
from pathlib import Path

import numpy as np
import pytest
import requests

import what_to_id.map_projects as mp
from what_to_id.inat import PER_PAGE, TIMEOUT
from what_to_id.map_projects import (
    PROJECTS_CA,
    Paced,
    Stop,
    decode_projects,
    encode_projects,
    main,
    project_meta,
    update_projects,
)

from .conftest import make_pool
from .test_map_projects import ASSETS, NOW, TWO, A, B, _Api, _node, _state, needs_node

GAP = 4
DAY = np.timedelta64(1, "D")


class _Timed:
    """_Api on a fake clock: each request takes a second, ``answers`` gives the nth request a
    status (or an exception) instead of the data, and no real time passes."""

    def __init__(self, api, answers=None, retry_after=None):
        self.api, self.answers, self.retry_after = api, answers or {}, retry_after
        self.t, self.spans = 0.0, []

    def clock(self):
        return self.t

    def sleep(self, s):
        assert s > 0
        self.t += s

    def get(self, url, **kw):
        start, n = self.t, len(self.spans)
        self.t += 1
        self.spans.append((start, self.t))
        code = self.answers.get(n, 200)
        if isinstance(code, Exception):
            raise code
        r = self.api.get(url, **kw)
        r.status_code = code
        r.headers = {"Retry-After": self.retry_after} if self.retry_after and code == 429 else {}
        return r

    def paced(self, budget=None, deadline=None):
        return Paced(self, GAP, budget, deadline, clock=self.clock, sleep=self.sleep)

    def waits(self):
        return [b[0] - a[1] for a, b in zip(self.spans, self.spans[1:], strict=False)]


def _run(state, pool, net, budget=None, projects=TWO, now=NOW):
    return update_projects(
        state,
        pool,
        d1="1900-01-01",
        now=now,
        session=net.paced(budget),
        projects=projects,
        reconcile=False,
    )


def test_every_request_waits_for_the_one_before_whatever_the_file_holds():
    # no list for the first project (as a national file without BC's), a 503 and a dropped
    # connection on the way: six requests, each at least GAP after the last one ended
    api = _Api({A: [10], B: range(1, PER_PAGE + 2)}, updated=range(1, PER_PAGE + 2))
    net = _Timed(api, {1: 503, 3: requests.ConnectionError("reset")})
    state, _ = _run(_state(**{f"p{B}": [1]}), range(1, 500), net)
    assert state[A]["ids"].tolist() == [10] and len(state[B]["ids"]) == PER_PAGE + 1
    assert len(net.spans) == 6 and min(net.waits()) >= GAP


def test_a_429_is_waited_out_and_its_retry_counts():
    api = _Api({A: [10, 20]}, updated=[20])
    net = _Timed(api, {0: 429}, retry_after="30")
    paced = net.paced(budget=2)
    state, _ = update_projects(
        _state(**{f"p{A}": [10]}),
        [10, 20],
        d1="1900-01-01",
        now=NOW,
        session=paced,
        projects=TWO[:1],
        reconcile=False,
    )
    assert state[A]["ids"].tolist() == [10, 20] and "above" not in state[A]
    assert net.waits() == [paced.pause] and paced.used == 2
    with pytest.raises(Stop, match="spent"):
        paced.get("u")


def test_a_run_out_of_requests_saves_how_far_it_got_and_the_next_carries_on():
    ids = list(range(1, 4 * PER_PAGE + 2))  # five pages
    api, old = _Api({A: ids, B: [7]}, updated=ids), _state(**{f"p{A}": [1], f"p{B}": [7]})
    net = _Timed(api)
    first, _ = _run(old, ids, net, budget=3)
    assert len(net.spans) == 3  # the budget holds; B was not asked for
    assert len(first[A]["ids"]) == 3 * PER_PAGE and first[A]["above"] == 3 * PER_PAGE
    assert first[A]["since"] == old[A]["since"] and first[A]["next"] == "2026-10-06T12:00:00Z"
    assert first[B]["since"] == old[B]["since"] and "above" not in first[B]
    # the cursor survives the file, and the next run asks only for what is left
    saved = decode_projects(encode_projects(first))
    api.calls.clear()
    done, _ = _run(saved, ids, _Timed(api), now=NOW + DAY)
    assert [c["id_above"] for c in api.calls if c["project_id"] == A] == [600, 800]
    assert {c["updated_since"] for c in api.calls if c["project_id"] == A} == {
        "2026-10-05T11:00:00Z"
    }
    assert done[A]["ids"].tolist() == ids
    # what changed below the cursor since the first run is the following run's to find
    assert done[A] | {"ids": 0} == {"ids": 0, "since": "2026-10-06T12:00:00Z"}
    assert done[B]["since"] == "2026-10-07T12:00:00Z"


def test_a_first_listing_cut_short_is_saved_off_the_map_and_the_next_run_finishes_it():
    ids = list(range(1, 4 * PER_PAGE + 2))  # five pages
    api, one = _Api({A: ids}), TWO[:1]
    # the count, then pages with a 429 before the second and the third: refused twice, but not in
    # a row, so the run goes on until its requests are spent
    net = _Timed(api, {2: 429, 4: 429})
    first, _ = _run({}, ids, net, budget=6, projects=one)
    assert len(net.spans) == 6 and len(first[A]["ids"]) == 3 * PER_PAGE
    assert first[A] | {"ids": 0} == {
        "ids": 0,
        "since": "",
        "above": 3 * PER_PAGE,
        "next": "2026-10-06T12:00:00Z",
    }
    blob = encode_projects(first)
    assert project_meta(blob, one) is None  # a part of a project is not a filter
    api.calls.clear()
    done, _ = _run(decode_projects(blob), ids, _Timed(api), projects=one, now=NOW + DAY)
    assert [c["id_above"] for c in api.calls] == [600, 800]
    assert not any("updated_since" in c for c in api.calls)  # the rest of it all, not the updates
    assert done[A]["ids"].tolist() == ids
    assert done[A] | {"ids": 0} == {"ids": 0, "since": "2026-10-06T12:00:00Z"}
    assert project_meta(encode_projects(done), one)["list"][0]["n"] == len(ids)


@pytest.mark.parametrize(
    ("answers", "retry_after", "asked", "more"),
    [
        ({1: 429, 2: 429}, None, 3, []),
        ({1: 429}, "3600", 2, []),
        ({}, None, 1, ["--budget", "1"]),
        # the second request would start 5 s in, after the gap
        ({}, None, 1, ["--deadline", "5"]),
    ],
    ids=["twice", "a long Retry-After", "the budget", "the deadline"],
)
def test_a_second_429_a_long_wait_the_budget_or_the_deadline_ends_the_run_with_its_work_saved(
    tmp_path, monkeypatch, answers, retry_after, asked, more
):
    ids = list(range(1000, 1000 + PER_PAGE + 5))
    net = _Timed(_Api({A: ids}, updated=ids), answers, retry_after)
    monkeypatch.setattr(mp, "make_session", lambda retry: net)
    monkeypatch.setattr(mp, "Paced", lambda s, gap, budget, deadline: net.paced(budget, deadline))
    make_pool(10).to_parquet(tmp_path / "pool.parquet", index=False)
    state = tmp_path / "projects-ca.bin"
    old = _state(**{f"p{A}": [1000]})
    state.write_bytes(encode_projects(old))
    args = ["--pool", str(tmp_path / "pool.parquet"), "--state", str(state), "--d1", "1900-01-01"]
    assert main([*args, "--sleep", "4", "--no-reconcile", *more]) == 0
    got = decode_projects(state.read_bytes())
    assert len(net.spans) == asked  # nothing is asked after the stop
    assert got[A]["above"] == 1000 + PER_PAGE - 1 and got[A]["since"] == old[A]["since"]


def test_map_yml_updates_the_national_lists_politely_and_says_when_it_fails():
    yaml = pytest.importorskip("yaml")
    text = Path(__file__).parents[1].joinpath(".github/workflows/map.yml").read_text()
    steps = yaml.safe_load(text)["jobs"]["canada-map"]["steps"]
    names = [s.get("name") for s in steps]
    at = names.index("Update the national project lists")
    step, warn = steps[at], steps[at + 1]
    run = " ".join(step["run"].split())
    assert "what_to_id.map_projects" in run and "--sleep 4 " in run and "--no-reconcile" in run
    # no request starts after the deadline, however slow the answers: the last one can take
    # TIMEOUT, and three minutes are left for reading the pool and the upload
    deadline = int(run.split("--deadline ")[1].split()[0])
    assert "--budget 100 " in run and deadline + TIMEOUT + 180 <= step["timeout-minutes"] * 60
    assert step["continue-on-error"] is True and step["env"]["WHAT_TO_ID_PLACE_ID"] == "6712"
    # as the header says, only the scheduled run or a manual fetch asks iNaturalist
    assert step["if"].startswith("(github.event_name == 'schedule' || inputs.fetch == true) &&")
    assert run.endswith('gh release upload "$STATE_TAG" state-ca/projects-ca.bin --clobber')
    assert warn["if"] == f"steps.{step['id']}.outcome == 'failure'" and "::warning::" in warn["run"]
    # the file is fetched on every run, as the build after it reads it
    fetch = steps[at - 1]
    assert "projects-ca.bin" in fetch["run"] and "if" not in fetch
    build = steps[names.index("Build the national map and tree")]
    assert at < names.index(build["name"]) and "--projects state-ca/projects-ca.bin" in build["run"]


def test_the_national_projects_are_what_the_rule_picks_from_the_saved_counts():
    rule = runpy.run_path(str(Path(__file__).parents[1] / "scripts/national_projects.py"))
    picked = rule["pick"](rule["saved"]())
    assert [{"id": r["id"], "title": r["title"]} for r in picked] == list(PROJECTS_CA)


@needs_node
def test_page_reads_how_old_the_lists_are_from_the_file():
    state = _state(**{f"p{A}": [5], f"p{B}": [7], "p1": [9]})
    state[B]["since"], state[1]["since"] = "2026-09-30T00:00:00Z", "2026-01-01T00:00:00Z"
    raw = gzip.decompress(encode_projects(state))
    got = _node(
        f"var b=Buffer.from('{raw.hex()}','hex'),"
        "buf=b.buffer.slice(b.byteOffset,b.byteOffset+b.length);"
        # the oldest of the projects the page lists; project 1 is in the file only
        f"console.log(JSON.stringify(projDecode(buf,[{{id:{A}}},{{id:{B}}}]).since));"
    )
    assert got == "2026-09-30T00:00:00Z"


# a stand-in page: the Projects box keeps what is added to it, and the list file loads at once
PAGE = """
function E(tag){return {tag:tag,kids:[],dataset:{},classList:{toggle:function(){}},
  appendChild:function(c){this.kids.push(c);return c;},setAttribute:function(){},
  getAttribute:function(){return '';},addEventListener:function(){}};}
var box=E('details'),CH={show:function(){}},
  document={getElementById:function(i){return i==='projbox'?box:null;},createElement:E};
function fr(s){var r=I18N_FR.rules.filter(function(r){return r[0].test(s);})[0];
  return r?s.replace(r[0],r[1]):null;}
var b=Buffer.from(HEX,'hex'),pj=projectFilter({meta:{place_id:PLACE,projects:{file:'f',list:LIST}},
  hash:new URLSearchParams('projects='+LIST[0].id),changed:function(){}});
pj.load(function(){return Promise.resolve(b.buffer.slice(b.byteOffset,b.byteOffset+b.length));});
setTimeout(function(){
  var said=box.kids.filter(function(k){return k.tag==='p'&&k.textContent;})
    .map(function(k){return k.textContent;});
  console.log(JSON.stringify({box:said,fr:said.map(fr),note:pj.uncounted()}));},0);
"""
DATED = (
    "Project lists were last updated on 1 October 2026. A record added to a project since then is "
    "missing, and one removed from a project may still be listed."
)
DATED_FR = (
    "Listes de projets mises à jour le 1er octobre 2026. Une observation ajoutée à un projet depuis"
    " n’y figure pas, et une observation retirée d’un projet peut encore y figurer."
)
NOTE = (
    "Identify goes by iNaturalist's project lists as they are now, so it can open a few more or "
    "fewer records than the map counts."
)


@needs_node
@pytest.mark.parametrize(
    ("place", "want"),
    [
        (6712, {"box": [DATED], "fr": [DATED_FR], "note": NOTE}),
        (7085, {"box": [], "fr": [], "note": ""}),
    ],
    ids=["Canada", "BC"],
)
def test_only_the_national_page_says_how_old_the_lists_are_and_what_identify_goes_by(place, want):
    """The date line is in French on Identify, by identify_fr.js's rule; the note is the map's,
    which has no French."""
    state = _state(**{f"p{A}": [5]})
    state[A]["since"] = "2026-10-01T00:00:00Z"
    raw = gzip.decompress(encode_projects(state))
    head = f"var HEX='{raw.hex()}',PLACE={place},LIST={json.dumps([{'id': A, 'title': 'T'}])};"
    french = (ASSETS.parent / "identify_assets" / "identify_fr.js").read_text()
    assert _node(french + "\n" + head + PAGE) == want
