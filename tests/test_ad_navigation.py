"""Redirect/popup ke host iklan: keputusan murni + aturan $popup + is_ad_host."""
from __future__ import annotations

import pytest

from frame.adblock import AdBlocker
from frame.core import ad_navigation_blocked


def _blocker(hosts=(), popup=(), third=(), wl=()):
    b = AdBlocker.__new__(AdBlocker)
    b.enabled = True
    b.blocked_count = 0
    b._hosts, b._hosts_popup = set(hosts), set(popup)
    b._hosts_third_party, b._whitelist = set(third), set(wl)
    for n in ("_skipped_multi_options", "_skipped_unknown_options",
              "_skipped_regex"):
        setattr(b, n, 0)
    return b


@pytest.mark.parametrize("user,popup_first,expected", [
    (False, False, True),    # redirect/script otomatis ke host iklan
    (True, False, False),    # user mengetik / klik link biasa
    (True, True, True),      # popup baru langsung ke host iklan (klik dibajak)
    (False, True, True),
])
def test_ad_navigation_decision(user, popup_first, expected):
    assert ad_navigation_blocked(
        host_is_ad=True, is_main_frame=True, user_initiated=user,
        is_popup_first_load=popup_first,
    ) is expected


def test_non_ad_or_subframe_never_blocked():
    assert not ad_navigation_blocked(
        host_is_ad=False, is_main_frame=True, user_initiated=False,
        is_popup_first_load=True)
    assert not ad_navigation_blocked(
        host_is_ad=True, is_main_frame=False, user_initiated=False,
        is_popup_first_load=True)


def test_is_ad_host_matches_subdomains_whitelist_and_toggle():
    b = _blocker(hosts={"popads.net"}, popup={"evil.example"},
                 third={"trk.test"}, wl={"ok.popads.net"})
    assert b.is_ad_host("popads.net")
    assert b.is_ad_host("x.popads.net")
    assert b.is_ad_host("a.evil.example")
    assert b.is_ad_host("trk.test")
    assert not b.is_ad_host("ok.popads.net")        # whitelist menang
    assert not b.is_ad_host("notpopads.net")
    assert not b.is_ad_host("example.com")
    assert not b.is_ad_host("")
    b.enabled = False
    assert not b.is_ad_host("popads.net")


def test_parse_popup_rules():
    b = _blocker()
    assert b._parse_abp_rule("||pop.example^$popup")
    assert b._parse_abp_rule("||pop2.example^$popup,third-party")
    assert b._parse_abp_rule("||pop3.example^$third-party,popup")
    assert b._hosts_popup == {"pop.example", "pop2.example", "pop3.example"}
    assert not b._hosts and not b._hosts_third_party
    # `@@...$popup` tidak boleh mem-whitelist request jaringan biasa
    assert b._parse_abp_rule("@@||pop.example^$popup")
    assert not b._whitelist
    # aturan lama tetap berperilaku sama
    assert b._parse_abp_rule("||t.example^$third-party")
    assert "t.example" in b._hosts_third_party
    assert not b._parse_abp_rule("||x.example^$script,image")
    assert b._skipped_multi_options == 1
    assert not b._parse_abp_rule("||x.example^$domain=a.com")
    assert b._skipped_unknown_options == 1


def test_builtin_list_has_popup_networks():
    b = _blocker()
    b._load_builtin()
    hosts = b._hosts
    assert hosts, "daftar bawaan tidak boleh kosong"
    for h in ("popads.net", "propellerads.com", "exoclick.com"):
        assert h in hosts


def test_tab_under_blocks_even_with_recent_click():
    # Satu klik dibajak: popup dibuka, tab asal langsung dialihkan ke iklan.
    assert ad_navigation_blocked(
        host_is_ad=True, is_main_frame=True, user_initiated=True,
        is_popup_first_load=False, spawned_popup_recently=True,
    ) is True
    # Tanpa popup baru, klik link biasa tetap lolos.
    assert ad_navigation_blocked(
        host_is_ad=True, is_main_frame=True, user_initiated=True,
        is_popup_first_load=False, spawned_popup_recently=False,
    ) is False
