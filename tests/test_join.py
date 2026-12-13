import asyncio

from gryth_pyrolyze.cli import example


def test_join_preserves_instances_and_focus(tmp_path):
    path = tmp_path / "test.json"
    d = example("qt6", store=path)
    try:
        board = d.workbench
        initial = board.snapshot.docking_layout
        first = board.presentation.active
        second = d.settings().tab_id
        assert second != first
        assert d.sessions[first].read(d.keys.APPEARANCE) == d.sessions[second].read(
            d.keys.APPEARANCE
        )
        ids = dict(d.sessions)
        board.split(second, region="side", edge="below")
        board.select(first)
        board.join()
        assert board.snapshot.docking_layout == initial
        assert board.presentation.active == first and ids == d.sessions
        assert [t.id for t in board.snapshot.regions[1].tabs] == [first, second]
        board.join()
        assert len(board.snapshot.regions) == 1 and ids == d.sessions
        assert d.save()
    finally:
        asyncio.run(d.shutdown())
    d = example("qt6", store=path)
    try:
        assert len(d.workbench.snapshot.regions) == 1
        d.settings()
        assert len(d.workbench.snapshot.regions[0].tabs) == 5
    finally:
        asyncio.run(d.shutdown())


def test_join_with_tear_out_and_empty_pane():
    d = example("tk")
    board = d.workbench
    release = board.register_outlet()
    try:
        tab_id = board.presentation.active
        session = d.sessions[tab_id]
        board.split(tab_id, region="side", edge="left")
        board.detach(tab_id)
        assert board.join()
        (host,) = board.presentation.floating
        assert host.home == "side"
        board.request_window_close(host)
        assert d.sessions[tab_id] is session and board.presentation.active == tab_id
        assert len(board.presentation.regions) == 2
    finally:
        release()
        asyncio.run(d.shutdown())
