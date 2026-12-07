from pixowl import paths, servicemgr


def test_launchd_plist(tmp_home):
    s = servicemgr.launchd_plist("/opt/py/bin/python3")
    assert "<string>dev.pixowl.service</string>" in s
    assert "<string>/opt/py/bin/python3</string>\n\t\t<string>-m</string>\n\t\t<string>pixowl</string>" in s
    assert "<key>RunAtLoad</key>" in s and "<key>KeepAlive</key>" in s
    assert str(paths.log_path()) in s


def test_systemd_unit(tmp_home):
    s = servicemgr.systemd_unit("/usr/bin/python3")
    assert "ExecStart=/usr/bin/python3 -m pixowl service run" in s
    assert "Restart=on-failure" in s
    assert "WantedBy=default.target" in s


def test_logs_tail(tmp_home):
    paths.state_dir().mkdir(parents=True)
    paths.log_path().write_text("\n".join(f"line {i}" for i in range(100)))
    out = servicemgr.logs(3)
    assert out.splitlines() == ["line 97", "line 98", "line 99"]
