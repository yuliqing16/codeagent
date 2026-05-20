import asyncio
import os
import signal
import tempfile

import pytest

from codeflow.tools.monitor import BackgroundTaskManager, MonitorTool


@pytest.mark.asyncio
async def test_bg_manager_start_and_read():
    mgr = BackgroundTaskManager()
    task_id = await mgr.start("echo hello")
    await asyncio.sleep(0.5)
    result = await mgr.read(task_id)
    assert "hello" in result
    await mgr.cleanup()


@pytest.mark.asyncio
async def test_bg_manager_list():
    mgr = BackgroundTaskManager()
    await mgr.start("sleep 30")
    listing = mgr.list()
    assert "bg:" in listing
    await mgr.cleanup()


@pytest.mark.asyncio
async def test_bg_manager_stop():
    mgr = BackgroundTaskManager()
    task_id = await mgr.start("sleep 30")
    result = await mgr.stop(task_id)
    assert "stopped" in result.lower() or "killed" in result.lower()
    await mgr.cleanup()


@pytest.mark.asyncio
async def test_bg_manager_read_unknown_task():
    mgr = BackgroundTaskManager()
    result = await mgr.read("bg:999")
    assert "not found" in result.lower()


@pytest.mark.asyncio
async def test_bg_manager_stop_unknown_task():
    mgr = BackgroundTaskManager()
    result = await mgr.stop("bg:999")
    assert "not found" in result.lower()


@pytest.mark.asyncio
async def test_bg_manager_read_completed_task():
    mgr = BackgroundTaskManager()
    task_id = await mgr.start("echo done")
    await asyncio.sleep(0.5)
    result = await mgr.read(task_id)
    assert "done" in result
    assert "exit" in result.lower()
    await mgr.cleanup()


@pytest.mark.asyncio
async def test_bg_manager_read_includes_stderr():
    mgr = BackgroundTaskManager()
    task_id = await mgr.start(
        "python3 -c 'import sys; print(\"out\"); print(\"err\", file=sys.stderr)'"
    )
    await asyncio.sleep(0.5)
    result = await mgr.read(task_id)
    assert "out" in result
    assert "err" in result
    await mgr.cleanup()


@pytest.mark.asyncio
async def test_bg_manager_stop_terminates_child_process_group():
    mgr = BackgroundTaskManager()
    fd, marker_path = tempfile.mkstemp()
    os.close(fd)
    command = (
        "python3 -c 'import os,time; "
        f"open(\"{marker_path}\", \"w\").write(str(os.getpid())); "
        "time.sleep(60)'"
    )
    task_id = await mgr.start(command)
    await asyncio.sleep(0.5)

    with open(marker_path, encoding="utf-8") as marker:
        child_pid = int(marker.read())

    try:
        await mgr.stop(task_id)
        await asyncio.sleep(0.5)

        with pytest.raises(ProcessLookupError):
            os.kill(child_pid, 0)
    finally:
        try:
            os.kill(child_pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        os.unlink(marker_path)


@pytest.mark.asyncio
async def test_monitor_tool_read_action():
    mgr = BackgroundTaskManager()
    tool = MonitorTool(bg_manager=mgr)
    task_id = await mgr.start("echo monitor_test")
    await asyncio.sleep(0.5)
    result = await tool.execute(action="read", task_id=task_id)
    assert "monitor_test" in result
    await mgr.cleanup()


@pytest.mark.asyncio
async def test_monitor_tool_list_action():
    mgr = BackgroundTaskManager()
    tool = MonitorTool(bg_manager=mgr)
    await mgr.start("sleep 30")
    result = await tool.execute(action="list")
    assert "bg:" in result
    await mgr.cleanup()


@pytest.mark.asyncio
async def test_monitor_tool_read_requires_task_id():
    mgr = BackgroundTaskManager()
    tool = MonitorTool(bg_manager=mgr)
    result = await tool.execute(action="read")
    assert "error" in result.lower() or "required" in result.lower()
