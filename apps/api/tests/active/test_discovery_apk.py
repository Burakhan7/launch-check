"""Bağlı APK raporundaki yollar aktif teste uç olarak girer (API sunucularında ana sayfa keşfi
uç bulamaz)."""

from launchcheck.active.discovery import apk_endpoint_urls

UNSAFE = ["logout", "delete", "remove", "sil"]


def test_apk_paths_become_urls_on_the_verified_origin() -> None:
    urls = apk_endpoint_urls(
        ["/wardrobe/items", "/wardrobe/items/", "/outfits/evaluate", "/", "", "nope"],
        "https://api.luviaapp.uk",
        UNSAFE,
        20,
    )
    assert urls == [
        "https://api.luviaapp.uk/wardrobe/items",
        "https://api.luviaapp.uk/outfits/evaluate",
    ]


def test_unsafe_and_traversal_paths_are_never_used() -> None:
    urls = apk_endpoint_urls(
        ["/wardrobe/items/delete", "/auth/LOGOUT", "/../etc/passwd", "/photos/remove", "/ok"],
        "https://api.example.com",
        UNSAFE,
        20,
    )
    assert urls == ["https://api.example.com/ok"]


def test_limit_is_respected() -> None:
    paths = [f"/items/{i}" for i in range(30)]
    assert len(apk_endpoint_urls(paths, "https://api.example.com", UNSAFE, 5)) == 5
