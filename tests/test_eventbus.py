from localbench.eventbus import EventBus, read_events
from localbench.events import EventType


def test_emit_writes_to_log_file(tmp_path):
    log_path = tmp_path / "events.jsonl"
    bus = EventBus(run_id="r1", log_path=log_path)
    bus.emit(EventType.RUN_STARTED, model="m1")
    bus.emit(EventType.RUN_FINISHED, status="passed")
    bus.close()

    events = list(read_events(log_path))
    assert len(events) == 2
    assert events[0].type == EventType.RUN_STARTED
    assert events[0].payload["model"] == "m1"
    assert events[1].type == EventType.RUN_FINISHED


def test_sequence_numbers_are_monotonic(tmp_path):
    bus = EventBus(run_id="r1", log_path=tmp_path / "e.jsonl")
    evs = [bus.emit(EventType.LOG, message=str(i)) for i in range(5)]
    bus.close()
    seqs = [e.seq for e in evs]
    assert seqs == sorted(seqs)
    assert len(set(seqs)) == 5


def test_live_subscriber_receives_same_events_as_persisted_log(tmp_path):
    """The core consistency guarantee: whatever a live subscriber (e.g. the
    UI) sees must be exactly what ends up in the persisted log."""
    log_path = tmp_path / "e.jsonl"
    bus = EventBus(run_id="r1", log_path=log_path)

    received = []
    bus.subscribe(lambda ev: received.append(ev))

    bus.emit(EventType.TASK_STARTED, benchmark_id="b1")
    bus.emit(EventType.MODEL_TOKEN, text="hello")
    bus.emit(EventType.TOOL_CALL_REQUESTED, tool="read_file")
    bus.close()

    persisted = list(read_events(log_path))
    assert len(received) == len(persisted) == 3
    for live_ev, persisted_ev in zip(received, persisted):
        assert live_ev.type == persisted_ev.type
        assert live_ev.payload == persisted_ev.payload
        assert live_ev.seq == persisted_ev.seq


def test_subscriber_exception_does_not_stop_event_emission(tmp_path):
    log_path = tmp_path / "e.jsonl"
    bus = EventBus(run_id="r1", log_path=log_path)

    def bad_subscriber(ev):
        raise RuntimeError("subscriber blew up")

    bus.subscribe(bad_subscriber)
    bus.emit(EventType.LOG, message="first")
    bus.emit(EventType.LOG, message="second")  # must still be recorded
    bus.close()

    events = list(read_events(log_path))
    log_events = [e for e in events if e.type == EventType.LOG]
    assert len(log_events) == 2


def test_multiple_subscribers_all_receive_events(tmp_path):
    bus = EventBus(run_id="r1", log_path=tmp_path / "e.jsonl")
    a, b = [], []
    bus.subscribe(a.append)
    bus.subscribe(b.append)
    bus.emit(EventType.LOG, message="x")
    bus.close()
    assert len(a) == 1
    assert len(b) == 1


def test_read_events_on_missing_file_yields_nothing(tmp_path):
    events = list(read_events(tmp_path / "does_not_exist.jsonl"))
    assert events == []
