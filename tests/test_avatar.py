import io

from PIL import Image


def image_bytes(size=(320, 200), color="royalblue"):
    raw = io.BytesIO()
    Image.new("RGB", size, color).save(raw, format="PNG")
    return raw.getvalue()


def upload(client, payload=None, name="me.png", kind="image/png"):
    return client.post(
        "/api/v1/me/avatar",
        files={"file": (name, payload if payload is not None else image_bytes(), kind)},
    )


def test_avatar_upload_is_square_public_and_replaced(env):
    one, guest, db = env["one"], env["guest"], env["db"]
    first = upload(one)
    assert first.status_code == 200, first.text
    user = first.json()["user"]
    assert user["nickname"] == "one" and "email" in user
    url = user["avatar_url"]
    assert url.startswith("/api/v1/media/")

    media = guest.get(url)
    assert media.status_code == 200
    assert media.headers["content-type"] == "image/webp"
    assert media.headers["cache-control"] == "public, max-age=3600"
    with Image.open(io.BytesIO(media.content)) as image:
        assert image.size == (256, 256)

    assert one.get("/api/v1/me").json()["user"]["avatar_url"] == url
    assert user["id"] == one.get("/api/v1/me").json()["user"]["id"]

    second = upload(one, image_bytes((500, 260), "goldenrod"), "second.png")
    assert second.status_code == 200, second.text
    new_url = second.json()["user"]["avatar_url"]
    assert new_url != url

    assert guest.get(url).status_code == 404
    avatars = [
        asset
        for asset in db.list("media_assets", owner_id=user["id"])
        if asset["purpose"] == "avatar"
    ]
    assert [asset["id"] for asset in avatars] == [new_url.rsplit("/", 1)[-1]]
    assert avatars[0]["width"] == avatars[0]["height"] == 256


def test_avatar_rejects_bad_input_and_requires_login(env):
    one, guest = env["one"], env["guest"]
    assert guest.post(
        "/api/v1/me/avatar", files={"file": ("me.png", image_bytes(), "image/png")}
    ).status_code == 401
    assert upload(one, b"not-an-image").status_code == 400
    assert upload(one, b"x" * (2 * 1024 * 1024 + 1)).status_code == 400
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10"/></svg>'
    assert upload(one, svg, name="me.svg", kind="image/svg+xml").status_code == 400


def test_author_avatar_is_exposed_in_public_forum(env):
    one, guest, db = env["one"], env["guest"], env["db"]
    url = upload(one).json()["user"]["avatar_url"]
    user_id = one.get("/api/v1/me").json()["user"]["id"]
    problem = db.get("problems", id="test-q1")
    db.put("problems", {**problem, "status": "published"})
    db.put(
        "solutions",
        {
            "id": user_id + ":test-q1",
            "user_id": user_id,
            "problem_id": "test-q1",
            "body": "公开题解",
            "image_ids": [],
            "status": "approved",
            "version": 1,
            "created_at": "2026-12-04T00:00:00+00:00",
            "updated_at": "2026-12-04T00:00:00+00:00",
        },
    )
    item = guest.get("/api/v1/forum").json()["items"][0]
    assert item["author"] == "one"
    assert item["author_avatar_url"] == url
    assert guest.get(url).status_code == 200
