import asyncio

from pyrolyze.magic_tabs import Rejected

from desk_fixture import example


def test_focus_does_not_change_floating_placement():
    d = example("tk")
    board = d.workbench
    release = board.register_outlet()
    try:
        tab_id = board.presentation.active
        other = next(key for key in d.sessions if key != tab_id)
        board.detach(tab_id)
        floating = board.presentation.floating
        d.focus(other)
        assert any(r.selected == other for r in board.presentation.regions)
        layout = board.presentation.regions
        d.focus(tab_id)
        assert board.presentation.active == tab_id
        assert board.presentation.floating == floating
        assert board.presentation.regions == layout
        d.dock(tab_id)
        assert not board.presentation.floating
        assert any(r.selected == tab_id for r in board.presentation.regions)
        assert isinstance(d.dock(tab_id), Rejected)
        d.close(tab_id)
        assert isinstance(d.focus(tab_id), Rejected)
    finally:
        release()
        asyncio.run(d.shutdown())


def test_deferred_focus_cannot_follow_a_replacement_window():
    from gryth_pyrolyze.shell import Shell

    d = example("tk")
    board = d.workbench
    release = board.register_outlet()
    host = d.host = Shell(d, None)
    try:
        tab_id = board.presentation.active
        board.detach(tab_id)
        d.focus(tab_id)
        # No caption has mounted yet. The same tab is docked and torn
        # out again before the provider can deliver the original request.
        host._deliver_focus(board.presentation)
        assert host.pending_focus is not None
        d.dock(tab_id)
        board.detach(tab_id)
        host._deliver_focus(board.presentation)
        assert host.pending_focus is None
    finally:
        host.close()
        release()
        asyncio.run(d.shutdown())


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


def test_tear_out_collapses_split_and_docks_to_original_pane():
    d = example("tk")
    board = d.workbench
    release = board.register_outlet()
    try:
        tab_id = board.presentation.active
        session = d.sessions[tab_id]
        board.split(tab_id, region="side", edge="left")
        board.detach(tab_id)
        assert board.snapshot.docking_layout.children == ("main", "side")
        (host,) = board.presentation.floating
        assert host.home == "side"
        d.reveal(tab_id)
        assert d.sessions[tab_id] is session and board.presentation.active == tab_id
        assert len(board.presentation.regions) == 2
        board.detach(tab_id)
        new_window, = board.presentation.floating
        board.request_window_close(host)
        assert d.sessions[tab_id] is session and not session.retired
        board.request_window_close(new_window)
        assert session.retired and tab_id not in d.sessions
    finally:
        release()
        asyncio.run(d.shutdown())


def test_vacated_half_promotes_survivor_without_changing_original_areas():
    d = example("qt6")
    board = d.workbench
    try:
        original = board.snapshot.docking_layout
        settings = board.snapshot.active
        main = board.snapshot.regions[0]
        # Settings can leave an empty permanent side pane while it is below Main.
        board.split(settings, region="main", edge="below")
        assert len(board.snapshot.regions) == 3
        board.move(settings, region="side")
        assert board.snapshot.docking_layout == original
        assert board.snapshot.regions[0] == main

        # Now empty the original half of the split instead of the new half.
        first, second = main.tabs
        board.split(first.id, region="main", edge="above")
        added = board.snapshot.regions[0].id
        board.move(second.id, region=added)
        assert board.snapshot.docking_layout == original
        assert board.snapshot.regions[0].tabs == main.tabs
        assert board.snapshot.regions[0].selected == board.snapshot.active == second.id
        assert not any(t.retired for t in d.sessions.values())
    finally:
        asyncio.run(d.shutdown())


def test_nested_splits_close_one_at_a_time_and_repair_old_layout():
    d = example("tk")
    try:
        board = d.workbench
        original = board.snapshot.docking_layout
        first = d.settings().tab_id
        second = d.settings().tab_id
        board.split(first, region="side", edge="right")
        middle = board.snapshot.docking_layout
        board.split(second, region=middle.children[1].children[1], edge="below")
        board.close(second)
        assert board.snapshot.docking_layout == middle
        old = d.snapshot()
        board.close(first)
        assert board.snapshot.docking_layout == original
        # Earlier versions saved empty splits after a move.
        for row in old["tabs"]:
            if row["region"].startswith("side.split-"):
                row["region"] = "main"
        restored = example("tk", snapshot=old)
        try:
            assert restored.workbench.snapshot.docking_layout == original
            assert len(restored.sessions) == len(old["tabs"])
        finally:
            asyncio.run(restored.shutdown())
    finally:
        asyncio.run(d.shutdown())
