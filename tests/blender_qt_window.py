"""Qt ウィンドウの GUI テスト（PySide6 が使える Blender で実行する）。

実行: blender --python tests/blender_qt_window.py
環境変数 SIWE_PYSIDE_PATH に PySide6 の入ったフォルダを指定すると sys.path に加える。
SIWE_SHOT_DIR を指定すると、ウィンドウのスクリーンショットをそこへ保存する。
"""

import os
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if os.environ.get("SIWE_PYSIDE_PATH"):
    sys.path.insert(0, os.environ["SIWE_PYSIDE_PATH"])
import si_weight_editor as siwe  # noqa: E402
from si_weight_editor import mesh_io, table  # noqa: E402
from si_weight_editor.qt import runtime  # noqa: E402

RESULTS = []


def check(name: str, ok: bool, detail: str = "") -> None:
    """検証結果を記録して表示する。"""
    RESULTS.append(ok)
    print(f"QTTEST {'OK' if ok else 'NG'} {name} {detail}")


def setup() -> None:
    """メッシュと頂点グループを作り、頂点を選んで Qt ウィンドウを開く。"""
    siwe.register()
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=4, y_subdivisions=4, size=2)
    obj = bpy.context.object
    for n in ("spine", "arm.L", "arm.R", "upperArm_twist_01"):
        obj.vertex_groups.new(name=n)
    obj.vertex_groups["spine"].add(list(range(25)), 0.6, "REPLACE")
    obj.vertex_groups["arm.L"].add(list(range(25)), 0.4, "REPLACE")
    mesh_io.set_selected_vertices(obj, set(range(8)))
    bpy.ops.ed.undo_push(message="setup")
    s = bpy.context.window_manager.siwe
    s.filter_zero = True
    result = bpy.ops.siwe.open_qt_window()
    check("open", result == {"FINISHED"} and len(runtime._windows) == 1)


def obj_():
    """メッシュを名前で引く（Undo 後は古い参照が無効になるため、毎回引き直す）。"""
    return bpy.data.objects["Grid"]


def win():
    """開いている Qt ウィンドウを返す。"""
    return runtime._windows[0]


def test_table() -> None:
    """表のサイズと、見出し・値が反映されているかを確認する。"""
    w = win()
    check("rows", w.model.rowCount() == 8, str(w.model.rowCount()))
    check("cols (zero filtered)", w.model.columnCount() == 2, str(w.model.columnCount()))
    idx = w.model.index(0, 0)
    check("cell text", w.model.data(idx) == "0.600", str(w.model.data(idx)))
    from PySide6.QtCore import Qt
    check("header text", w.model.headerData(0, Qt.Orientation.Horizontal) == "spine")


def test_apply() -> None:
    """セルを選択して Apply し、Blender のウェイトが変わることと Undo を確認する。"""
    from PySide6.QtCore import QItemSelectionModel as S
    w = win()
    sel = w.view.selectionModel()
    sel.select(w.model.index(0, 1), S.SelectionFlag.Select)  # arm.L の 1 行目
    w.value_box.setValue(0.9)
    w.apply()
    got = mesh_io.read_weights(obj_(), [0])[0]
    check("apply abs", abs(got["arm.L"] - 0.9) < 1e-4 and abs(got["spine"] - 0.1) < 1e-4, str(got))
    check("model updated", w.model.data(w.model.index(0, 1)) == "0.900", str(w.model.data(w.model.index(0, 1))))
    bpy.ops.ed.undo()
    got = mesh_io.read_weights(obj_(), [0])[0]
    check("undo", abs(got["arm.L"] - 0.4) < 1e-4, str(got))
    w.reload(force=True)


def test_lock() -> None:
    """ロックしたセルが Apply で変わらないことを確認する。"""
    from PySide6.QtCore import QItemSelectionModel as S
    w = win()
    sel = w.view.selectionModel()
    sel.clear()
    sel.select(w.model.index(0, 0), S.SelectionFlag.Select)  # spine をロック
    w.run("siwe.lock", sync=True, mode="LOCK")
    check("lock flag", any(w.model.snap.locked))
    sel.clear()
    sel.select(w.model.index(0, 1), S.SelectionFlag.Select)
    w.value_box.setValue(0.9)
    w.apply()
    got = mesh_io.read_weights(obj_(), [0])[0]
    check("locked kept", abs(got["spine"] - 0.6) < 1e-4, str(got))
    w.run("siwe.lock", mode="CLEAR")


def test_header_double_click() -> None:
    """見出しのダブルクリックで、その列が全頂点ロック → 再度でアンロックされることを確認する。"""
    w = win()
    w.reload(force=True)
    w.header.sectionDoubleClicked.emit(1)
    nc = len(w.model.snap.col_names)
    locked = w.model.snap.locked
    check("header lock", all(locked[r * nc + 1] for r in range(len(w.model.snap.verts))) and not any(locked[r * nc] for r in range(len(w.model.snap.verts))))
    w.header.sectionDoubleClicked.emit(1)
    check("header unlock", not any(w.model.snap.locked))


def test_edit_mode_undo() -> None:
    """Edit モードで Qt から Apply し、同じ Edit モードのまま Undo で戻ることを確認する（edit-mesh の Undo は別系統）。"""
    from PySide6.QtCore import QItemSelectionModel as S
    bpy.ops.object.mode_set(mode="EDIT")
    w = win()
    w.reload(force=True)
    w.view.selectionModel().clear()
    w.view.selectionModel().select(w.model.index(1, 1), S.SelectionFlag.Select)
    w.value_box.setValue(0.8)
    w.apply()
    got = mesh_io.read_weights(obj_(), [1])[1]
    check("edit-mode apply", abs(got["arm.L"] - 0.8) < 1e-4, str(got))
    bpy.ops.ed.undo()
    got = mesh_io.read_weights(obj_(), [1])[1]
    check("edit-mode undo", abs(got["arm.L"] - 0.4) < 1e-4, str(got))
    bpy.ops.object.mode_set(mode="OBJECT")
    win().reload(force=True)


def test_new_file_closes_window() -> None:
    """ウィンドウを開いたまま File > New しても、閉じられてクラッシュしないことを確認する。"""
    bpy.ops.wm.read_homefile(app_template="")
    check("new file closed window", len(runtime._windows) == 0, str(len(runtime._windows)))


def test_unregister_closes_window() -> None:
    """ウィンドウを開いたまま拡張機能を無効化（unregister）しても、閉じられてクラッシュしないことを確認する。"""
    bpy.ops.mesh.primitive_grid_add()
    mesh_io.set_selected_vertices(bpy.context.view_layer.objects.active, {0})
    from si_weight_editor.qt.window import _override
    with bpy.context.temp_override(**_override()):  # File > New 直後のタイマーには object が無いため、3D ビューのコンテキストで呼ぶ
        check("reopen", bpy.ops.siwe.open_qt_window() == {"FINISHED"} and len(runtime._windows) == 1)
    siwe.unregister()
    check("unregister closed window", len(runtime._windows) == 0)
    siwe.register()


def test_tools() -> None:
    """サブツールのボタンが、Qt から実行でき、結果が表に反映されることを確認する。"""
    from PySide6.QtCore import QItemSelectionModel as S
    w = win()
    w.reload(force=True)
    sel = w.view.selectionModel()
    sel.clear()
    for r in range(w.model.rowCount()):
        for c in range(w.model.columnCount()):
            sel.select(w.model.index(r, c), S.SelectionFlag.Select)
    check("smooth", w.run("siwe.smooth", sync=True))
    check("hammer keep zero", w.run("siwe.smooth", sync=True, hammer=True, keep_zero=True))
    # スムース設定ウィンドウ: 値が本体の設定とツールバーに反映される
    w.open_smooth_settings()
    sw = w._smooth_settings
    sw.iterations.setValue(3)
    sw.ratio.setValue(40)
    sw.obey_limit.setChecked(True)
    s = w.settings()
    check("smooth settings applied", s.smooth_iterations == 3 and abs(s.smooth_amount - 0.4) < 1e-6 and s.smooth_obey_limit)
    check("smooth toolbar synced", w.iter_box.value() == 3 and w.ratio_box.value() == 40)
    w.ratio_box.setValue(70)
    check("smooth window synced back", sw.ratio.value() == 70)
    check("smooth with settings", w.run("siwe.smooth", sync=True))
    s.smooth_obey_limit = False
    sw.close()
    check("cell copy", w.run("siwe.cell_copy", sync=True))
    sel.clear()
    sel.select(w.model.index(0, 0), S.SelectionFlag.Select)
    check("cell paste", w.run("siwe.cell_paste", sync=True))
    check("vertex copy", w.run("siwe.vertex_copy"))
    check("vertex paste", w.run("siwe.vertex_paste"))
    check("simple copy", w.run("siwe.simple_copy"))
    check("simple paste index", w.run("siwe.simple_paste", method="INDEX"))
    w.influence_edit.setText("extra")
    check("add influence", w.run("siwe.add_influence") and "extra" in obj_().vertex_groups)
    check("remove unused is safe", w.run("siwe.remove_unused"))
    check("failure is reported, not raised", w.run("siwe.merge_skinned") is False)


def test_input_popup_and_slider() -> None:
    """直接入力・右クリック入力の小窓と、ライブスライダー（ドラッグ全体が 1 回の Undo）を確認する。"""
    from PySide6.QtCore import QItemSelectionModel as S
    w = win()
    w.reload(force=True)
    base = mesh_io.read_weights(obj_(), [2])[2]
    sel = w.view.selectionModel()
    sel.clear()
    sel.select(w.model.index(2, 1), S.SelectionFlag.Select)

    # 数字の直接入力 → 小窓 → Enter で適用
    w.on_typed("7")
    popup = w._input_popup
    check("popup typed text", popup.box.lineEdit().text() == "7", popup.box.lineEdit().text())
    popup.box.lineEdit().setText("0.7")
    popup._accept()
    got = mesh_io.read_weights(obj_(), [2])[2]
    check("popup apply", abs(got["arm.L"] - 0.7) < 1e-4, str(got))
    bpy.ops.ed.undo()

    # 右クリック（Abs ではクリックしたセルの値が初期値）
    w.reload(force=True)
    sel = w.view.selectionModel()
    sel.clear()
    sel.select(w.model.index(2, 1), S.SelectionFlag.Select)
    w.open_input(clicked=w.model.index(2, 1))
    check("right click initial value", abs(w._input_popup.box.value() - 0.4) < 1e-4, str(w._input_popup.box.value()))
    w._input_popup.close()

    # ライブスライダー: 押す → 動かす → 戻す → 離す
    w.value_box.setValue(0.0)
    w.slider.sliderPressed.emit()
    w.slider.setValue(900)
    mid = mesh_io.read_weights(obj_(), [2])[2]
    check("slider live", abs(mid["arm.L"] - 0.9) < 1e-3, str(mid))
    w.slider.setValue(300)
    low = mesh_io.read_weights(obj_(), [2])[2]
    check("slider back", abs(low["arm.L"] - 0.3) < 1e-3 and abs(low["spine"] - 0.7) < 1e-3, str(low))
    w.slider.sliderReleased.emit()
    bpy.ops.ed.undo()
    after = mesh_io.read_weights(obj_(), [2])[2]
    check("slider is one undo step", abs(after["arm.L"] - base["arm.L"]) < 1e-4, str(after))
    w.reload(force=True)

    # 命名規則エディタとロック一括
    w.open_rule_editor()
    check("rule editor", w._rule_editor.isVisible())
    w._rule_editor.edit.setPlainText("_L,_R")
    w._rule_editor.applied.emit("_L,_R")
    check("rules applied", w.settings().mirror_rules == "_L,_R")
    w._rule_editor.close()
    w.lock_all(True)
    check("lock all", all(w.model.snap.locked))
    w.lock_all(False)
    check("unlock all", not any(w.model.snap.locked))


def send_wheel(widget, delta: int) -> None:
    """ウィジェットの中央へホイール 1 段分を送る（``delta`` は ±120）。

    ``sendEvent`` で作ったイベントは子から親へ伝わらないため、実際の操作と同じくウィンドウへの入力として送る。

    Args:
        widget: マウスが乗っている部品。
        delta: ホイールの回転量。
    """
    from PySide6 import QtCore, QtWidgets
    from PySide6.QtTest import QTest
    QtWidgets.QApplication.processEvents()
    top = widget.window()
    pos = widget.mapTo(top, widget.rect().center())
    hit = top.childAt(pos)
    if hit is None or not (hit is widget or widget.isAncestorOf(hit)):
        raise RuntimeError(f"ホイールの送り先が別の部品に隠れています: {type(widget).__name__} -> {type(hit).__name__}")
    QTest.wheelEvent(top.windowHandle(), QtCore.QPointF(pos), QtCore.QPoint(0, delta))
    QtWidgets.QApplication.processEvents()


def check_no_wheel(name: str, widget, read) -> None:
    """フォーカスを当てた部品に上下のホイールを送り、値が変わらないことを確認する。

    実際のマウス操作は子の入力欄に届いて親へ伝わるので、``lineEdit`` があればそこにも送る。

    Args:
        name: 結果に出す名前。
        widget: 対象の部品。
        read: 現在の値を返す関数。
    """
    targets = [widget]
    if hasattr(widget, "lineEdit") and widget.lineEdit() is not None:
        targets.append(widget.lineEdit())
    widget.setFocus()
    before = read()
    seen = []
    for target in targets:
        for delta in (120, -120):
            send_wheel(target, delta)
            seen.append(read())
    check(f"wheel keeps {name}", all(v == before for v in seen), f"{before!r} -> {seen!r}")


def test_wheel() -> None:
    """ホイールで値と選択が変わらないこと、表はスクロールできることを確認する。"""
    from PySide6.QtCore import QItemSelectionModel as S
    w = win()
    w.reload(force=True)
    sel = w.view.selectionModel()
    sel.clear()
    sel.select(w.model.index(2, 1), S.SelectionFlag.Select)

    def weights() -> dict:
        """頂点 2 の現在のウェイトを返す。"""
        return mesh_io.read_weights(obj_(), [2])[2]

    # ライブスライダー（ウェイトを書き込むので最優先）: 押していないとき
    w.slider.blockSignals(True)
    w.slider.setValue(500)
    w.slider.blockSignals(False)
    before = weights()
    check_no_wheel("slider position", w.slider, w.slider.value)
    check("wheel keeps weights (slider idle)", weights() == before, f"{before} -> {weights()}")

    # ライブスライダー: ドラッグ中（押している状態）
    w.slider.setValue(0)
    w.slider.sliderPressed.emit()
    w.slider.setValue(500)
    before = weights()
    for delta in (120, -120, -120):
        send_wheel(w.slider, delta)
    check("wheel keeps weights (slider dragging)", weights() == before, f"{before} -> {weights()}")
    check("wheel keeps slider while dragging", w.slider.value() == 500, str(w.slider.value()))
    w.slider.sliderReleased.emit()
    bpy.ops.ed.undo()
    w.reload(force=True)

    # 数値欄とドロップダウン（中ほどの値にして、上下どちらにも動けるようにする）
    w.limit_box.setValue(4)
    w.digit_box.setValue(3)
    w.value_box.setValue(0.5)
    w.ratio_box.setValue(50)
    w.iter_box.setValue(5)
    w.axis_box.setCurrentIndex(1)
    check_no_wheel("limit_box", w.limit_box, w.limit_box.value)
    check_no_wheel("digit_box", w.digit_box, w.digit_box.value)
    check_no_wheel("value_box", w.value_box, w.value_box.value)
    check_no_wheel("ratio_box", w.ratio_box, w.ratio_box.value)
    check_no_wheel("iter_box", w.iter_box, w.iter_box.value)
    check_no_wheel("axis_box", w.axis_box, w.axis_box.currentIndex)
    check_no_wheel("dir_box", w.dir_box, w.dir_box.currentIndex)

    # 後から作る小窓
    w.open_input()
    popup = w._input_popup
    popup.box.setValue(0.5)
    check_no_wheel("popup box", popup.box, popup.box.value)
    popup.close()
    w.open_smooth_settings()
    sw = w._smooth_settings
    check_no_wheel("smooth ratio", sw.ratio, sw.ratio.value)
    check_no_wheel("smooth iterations", sw.iterations, sw.iterations.value)
    sw.close()

    # 表はホイールでスクロールでき、選択は変わらない
    height = (w.view.minimumHeight(), w.view.maximumHeight())
    w.view.setFixedHeight(80)
    from PySide6 import QtWidgets
    QtWidgets.QApplication.processEvents()
    bar = w.view.verticalScrollBar()
    check("table is scrollable", bar.maximum() > 0, str(bar.maximum()))
    selected = w._selected_pairs()
    for name, target in (("viewport", w.view.viewport()), ("scrollbar", bar)):
        bar.setValue(0)
        send_wheel(target, -120)
        check(f"wheel scrolls table ({name})", bar.value() > 0, str(bar.value()))
    check("wheel keeps selection", w._selected_pairs() == selected, f"{selected} -> {w._selected_pairs()}")
    w.view.setMinimumHeight(height[0])
    w.view.setMaximumHeight(height[1])


def wheel_moves_focus(widget, holder) -> list[str]:
    """``holder`` にフォーカスがある状態で ``widget`` の上のホイールを回し、フォーカスが移った送り先を返す。

    フォーカスはウィンドウへの入力として送ったホイールでだけ移るため、``send_wheel`` を使う。

    Args:
        widget: ホイールを回す部品。
        holder: 最初にフォーカスを持つ部品（同じウィンドウ内）。

    Returns:
        フォーカスが移ったときの送り先の型名と回転量。移らなければ空。
    """
    from PySide6 import QtWidgets
    targets = [widget]
    if hasattr(widget, "lineEdit") and widget.lineEdit() is not None:
        targets.append(widget.lineEdit())
    moved = []
    for target in targets:
        for delta in (120, -120):
            holder.setFocus()
            QtWidgets.QApplication.processEvents()
            if holder.window().focusWidget() is not holder:
                raise RuntimeError(f"最初のフォーカスを当てられません: {type(holder).__name__}")
            send_wheel(target, delta)
            if holder.window().focusWidget() is not holder:
                moved.append(f"{type(target).__name__}{delta:+d}")
    return moved


def test_wheel_focus() -> None:
    """ホイールを回してもフォーカスが移らず、表の数字キー入力がそのまま使えることを確認する。"""
    from PySide6 import QtWidgets
    from PySide6.QtCore import QItemSelectionModel as S
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    w = win()
    w.reload(force=True)
    sel = w.view.selectionModel()
    sel.clear()
    sel.select(w.model.index(2, 1), S.SelectionFlag.Select)

    for name in ("slider", "limit_box", "digit_box", "value_box", "ratio_box", "iter_box", "axis_box", "dir_box"):
        widget = getattr(w, name)
        moved = wheel_moves_focus(widget, w.view)
        check(f"wheel keeps focus on table ({name})", not moved, str(moved))

        # 表を選んだ → ホイールを回した → 数字を打つ、で入力小窓が開く
        w.view.setFocus()
        send_wheel(widget, -120)
        w._input_popup = None
        QTest.keyClick(w.windowHandle(), Qt.Key.Key_7)
        QtWidgets.QApplication.processEvents()
        popup = w._input_popup
        typed = popup.box.lineEdit().text() if popup is not None else None
        check(f"digit opens popup after wheel ({name})", typed == "7", repr(typed))
        if popup is not None:
            popup.close()

    w.open_smooth_settings()
    sw = w._smooth_settings
    for name in ("ratio", "iterations"):
        moved = wheel_moves_focus(getattr(sw, name), sw.keep_zero)
        check(f"wheel keeps focus (smooth {name})", not moved, str(moved))
    sw.close()


def shot() -> None:
    """ウィンドウのスクリーンショットを保存する。"""
    out = os.environ.get("SIWE_SHOT_DIR")
    if out:
        win().grab().save(os.path.join(out, "qt_window.png"))


def finish() -> None:
    """結果を集計して Blender を終了する。"""
    runtime.close_all()
    print("QTTEST SUMMARY", "PASS" if all(RESULTS) else "FAIL", f"{sum(RESULTS)}/{len(RESULTS)}")
    bpy.ops.wm.quit_blender()


def schedule(steps) -> None:
    """各ステップを 0.6 秒間隔のタイマーで順に実行する。"""
    def make(fn, i):
        def run():
            try:
                fn()
            except Exception as exc:  # テスト失敗として記録して続行
                import traceback
                traceback.print_exc()
                check(fn.__name__, False, repr(exc))
            return None
        bpy.app.timers.register(run, first_interval=1.0 + 0.6 * i, persistent=True)
    for i, fn in enumerate(steps):
        make(fn, i)


schedule([setup, test_table, test_apply, test_lock, test_header_double_click, test_edit_mode_undo, test_tools, test_input_popup_and_slider, test_wheel, test_wheel_focus, shot,
          test_new_file_closes_window, test_unregister_closes_window, finish])
