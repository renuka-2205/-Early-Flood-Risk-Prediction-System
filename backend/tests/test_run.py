import socket

import pytest

import run


@pytest.fixture
def opened(monkeypatch):
    pages = []
    monkeypatch.setattr(run.webbrowser, "open", pages.append)
    return pages


def test_port_check_sees_a_listening_server(monkeypatch):
    with socket.socket() as server:
        server.bind((run.HOST, 0))
        server.listen()
        monkeypatch.setattr(run, "PORT", server.getsockname()[1])
        assert run.port_in_use()
    assert not run.port_in_use()


def test_unreachable_server_is_not_this_application(monkeypatch):
    monkeypatch.setattr(run, "URL", "http://127.0.0.1:1")

    assert not run.is_this_application()


def test_second_start_only_opens_the_browser(monkeypatch, opened):
    monkeypatch.setattr(run, "port_in_use", lambda: True)
    monkeypatch.setattr(run, "is_this_application", lambda: True)

    assert run.main(["--open"]) == 0
    assert opened == [run.URL]


def test_port_taken_by_another_program_is_an_error(monkeypatch, opened, capsys):
    monkeypatch.setattr(run, "port_in_use", lambda: True)
    monkeypatch.setattr(run, "is_this_application", lambda: False)

    assert run.main(["--open"]) == 1
    assert opened == [] and "another program" in capsys.readouterr().out


def test_browser_opens_only_once_the_server_answers(monkeypatch, opened):
    answers = iter([False, False, True])
    monkeypatch.setattr(run, "port_in_use", lambda: next(answers))

    assert run.open_when_ready(pause=0)
    assert opened == [run.URL]


def test_browser_wait_gives_up(monkeypatch, opened):
    monkeypatch.setattr(run, "port_in_use", lambda: False)

    assert not run.open_when_ready(attempts=2, pause=0)
    assert opened == []
