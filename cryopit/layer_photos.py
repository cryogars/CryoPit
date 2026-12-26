"""A layer's photographs stay with it when its depth is corrected.

A photograph is filed under the depths of its layer. They are part of what it is
(category, sha256, top, bottom), and its folder in uploads/ is named after them.
So a layer of 62-45 cm that becomes 62-40 cm takes its photographs along:

- In the pit itself the form knows which row became which, and says so with
  Archive (moves_for()).
- Between two computers nothing says it. For a photograph that is filed under no
  layer of the version that counts, the pit's versions say where its layer is now,
  and if they do not, the photographs that both have (followed()).

The rows change in the transaction that saves the pit (refile()). The files come
after them: attachment_storage.check_files(), at the end of every archive and
every import and each time the pit is looked at, puts a photograph that is in
another layer's folder where it belongs. A crash in between loses nothing.
"""
from __future__ import annotations

import json
import os
from collections import Counter
from pathlib import Path

from .attachment_limits import STRAT_PER_LAYER
from .attachment_storage import target_relpath

LAYER = "stratigraphy"
ONE_MORE = 10       # cm: what a joint more, or one less, counts for in _same()


def depths(payload):
    """The depths of a pit's layers, in the order of the form."""
    return [(r.get("top"), r.get("bottom")) for r in payload.get("stratigraphy") or []]


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def moves_for(conn, site_id, payload):
    """{where a layer's photographs are: where they belong} for a pit about to be
    saved, as the form said: "layers" has [top, bottom, top, bottom] for each one
    whose depth changed. What does not fit is left out: a photograph under an old
    depth is still in Attachments, and is no reason to refuse the pit.

    They hold for the version the form was opened from ("since"). When the pit
    has other layers by now, its photographs are not where the form thinks. That
    is so when an answer was lost and the same is sent twice, too: moved again,
    two layers that changed places would get each other's."""
    said, layers, moves = payload.get("photo_moves"), set(depths(payload)), {}
    if not isinstance(said, dict) or not isinstance(said.get("layers"), list):
        return {}
    for row in said["layers"]:
        if isinstance(row, list) and len(row) == 4 and all(map(_number, row)) \
                and tuple(row[2:]) in layers:
            moves.setdefault(tuple(row[:2]), tuple(row[2:]))
    versions = conn.execute(
        """SELECT was.raw_json,now.raw_json FROM sites s
             JOIN site_revisions now ON now.revision_id=s.current_revision_id
             JOIN site_revisions was ON was.site_id=s.site_id AND was.revision_id=?
            WHERE s.site_id=?""", (str(said.get("since")), site_id)).fetchone() if moves else None
    if not versions or len({tuple(depths(json.loads(raw))) for raw in versions}) > 1:
        return {}
    return moves


def _from_the_top(layers):
    return sorted((tuple(at) for at in layers if None not in at), reverse=True)


def _joints(layers):
    """Where the layers meet, from the top: [(the end of one, the top of the next)].
    Mostly it is one depth, unless a layer was forgotten there."""
    return list(zip([layers[0][0], *(bottom for _, bottom in layers)],
                    [*(top for top, _ in layers), layers[-1][1]])) if layers else []


def _same(old, new):
    """{a joint of one version: the same one in another}, as numbers: the way that
    changes least. A depth that was corrected moved one, however far, and a layer
    that was split in two has one more."""
    def moved(i, j):
        return min(sum(abs(a - b) for a, b in zip(old[i - 1], new[j - 1])) / 2, 2 * ONE_MORE - 1)
    cost = [[ONE_MORE * (i + j) for j in range(len(new) + 1)] for i in range(len(old) + 1)]
    for i in range(1, len(old) + 1):
        for j in range(1, len(new) + 1):
            cost[i][j] = min(cost[i - 1][j - 1] + moved(i, j),
                             cost[i - 1][j] + ONE_MORE, cost[i][j - 1] + ONE_MORE)
    same, i, j = {}, len(old), len(new)
    while i and j:
        if cost[i][j] == cost[i - 1][j - 1] + moved(i, j):
            i, j = i - 1, j - 1
            same[i] = j
        elif cost[i][j] == cost[i - 1][j] + ONE_MORE:
            i -= 1
        else:
            j -= 1
    return same


def _became(version, layers):
    """{a layer of another version: the same one here}: the one between the same
    joints. Seen from the top and from the bottom: where that differs, nobody can
    know."""
    old, new = _joints(version), _joints(layers)
    up, down = _same(old, new), _same(old[::-1], new[::-1])
    same = {i: j for i, j in up.items() if down.get(len(old) - 1 - i) == len(new) - 1 - j}
    return {at: layers[same[n]] for n, at in enumerate(version)
            if n in same and same.get(n + 1) == same[n] + 1}


def followed(counted, others, layers, versions, counted_deleted=(), others_deleted=()):
    """Where the layer photographs of two sides belong, for those that are under no
    layer of the version that counts: ({photograph of the side that counts: its
    depths}, {photograph of the other side: its depths}).

    ``counted`` and ``others`` are what the two sides have, as (category, sha256,
    top, bottom), and what each deleted, ``layers`` the depths of the version that
    counts, and ``versions`` those of the others there are.

    The versions say it first. Where they do not, or when two layers changed
    places, the photographs that both have do: one that each has once is the same
    one, before the correction and after, and the rest of its layer went along.
    One that was deleted follows its layer, and says nothing about it: it was on
    the wrong one, and may be on another now.

    What both have under the same old depth stays there. One of the side that
    counts moves only to a layer where the other side has it: it is there once."""
    order, versions = _from_the_top(layers), {tuple(_from_the_top(v)) for v in versions}
    counted, others, counted_deleted, others_deleted = (
        {tuple(p) for p in photos if p[0] == LAYER}
        for photos in (counted, others, counted_deleted, others_deleted))

    def loose(photos):
        return sorted((p for p in photos if p[2:] not in order),
                      key=lambda p: (p[2] is None, -(p[2] or 0), -(p[3] or 0), p[1]))

    def free(photo, there, known):      # the layers where it is there, and not known of here
        places = [(LAYER, photo[1], *at) for at in order]
        return [p[2:] for p in places if p in there and p not in known]

    lost, known = loose(others - counted), others | others_deleted
    old = {p[2:] for p in lost} | {p[2:] for p in loose(counted - others)} | {
        p[2:] for p in loose(others_deleted)}
    became = [_became(version, order) for version in versions if old & set(version)]
    by_versions = {at: {now[at] for now in became if at in now} for at in old}
    by_photos, times = {at: set() for at in old}, Counter(p[1] for p in lost)
    by_hand = {p[1] for p in counted_deleted | others_deleted}
    for photo in lost:
        places = free(photo, counted, known)
        if times[photo[1]] == len(places) == 1 and photo[1] not in by_hand:
            by_photos[photo[2:]].add(places[0])

    def layer_of(photo):
        said, seen = by_versions[photo[2:]], by_photos[photo[2:]]
        changed_places = said in [by_photos[at] for at in old - {photo[2:]}]
        [at] = seen if len(seen) == 1 and (len(said) != 1 or changed_places) else \
            said if len(said) == 1 else [None]
        return at

    went, back = {}, {}

    def put(photo, at, moves, *there):
        moves[photo] = at
        for photos in there:
            photos.add((LAYER, photo[1], *at))

    for photo in loose(others_deleted):
        if layer_of(photo):
            put(photo, layer_of(photo), went, known)
    for photo in lost:                  # one on two layers: first where its layer is
        if layer_of(photo) in free(photo, counted, known):
            put(photo, layer_of(photo), went, known, others)
    for photo in lost:
        if photo not in went:
            at = [*free(photo, counted, known), layer_of(photo), *free(photo, counted_deleted, known)]
            if any(at):
                put(photo, next(filter(None, at)), went, known, others)
    known = counted | counted_deleted
    for photo in loose(counted - others):
        at = free(photo, others, known)
        if at:
            put(photo, layer_of(photo) if layer_of(photo) in at else at[0], back, known)
    for photo in loose(others_deleted):
        at = free(photo, counted, others)
        if at and photo not in went:
            put(photo, at[0], went)
    return back, went


def filed_here(conn, site_id):
    """The photographs of a pit here, stored or still to arrive, as (category,
    sha256, top, bottom)."""
    return {tuple(row) for row in conn.execute(
        """SELECT category,sha256,top_cm,bottom_cm FROM attachments WHERE site_id=?1
            UNION SELECT category,COALESCE(server_sha256,client_sha256),top_cm,bottom_cm
                    FROM attachment_uploads WHERE site_id=?1 AND status='pending'""", (site_id,))}


def filed_there(record):
    """The same for a pit's file, or its line in a backup's index."""
    return {(a["category"], a["sha256"], a.get("top_cm"), a.get("bottom_cm"))
            for a in record.get("attachments") or []} | {
           (u["category"], u.get("client_sha256"), u.get("top_cm"), u.get("bottom_cm"))
            for u in record.get("attachment_uploads") or [] if u.get("status") == "pending"}


def filed_as(photos, where):
    """Photographs under the depths that ``where`` says, from followed()."""
    return {(*p[:2], *where.get(p, p[2:])) for p in photos}


def refiled(record, where):
    """The record of a pit from another computer, with its layer photographs under
    the depths that count here. ``where`` is what followed() said."""
    def put(item, digest):
        to = where.get((item["category"], digest, item.get("top_cm"), item.get("bottom_cm")))
        return {**item, "top_cm": to[0], "bottom_cm": to[1]} if to else item

    def put_upload(upload):
        key = upload.get("attachment_key")
        to = where.get(tuple(key)) if key else None
        if to:
            upload = {**upload, "attachment_key": [*key[:2], *to], "top_cm": to[0], "bottom_cm": to[1]}
        return upload if key else put(upload, upload.get("client_sha256"))

    photos, seen = [], set()
    for item in record.get("attachments") or []:
        item = put(item, item["sha256"])
        key = (item["category"], item["sha256"], item.get("top_cm"), item.get("bottom_cm"))
        if key not in seen:         # it was filed under both depths there
            seen.add(key)
            photos.append(item)
    return {**record, "attachments": photos,
            "attachment_uploads": [put_upload(u) for u in record.get("attachment_uploads") or []]}


def refile(conn, site_id, folder, where):
    """File layer photographs of a pit here under other depths. ``where(sha256,
    (top, bottom))`` says under which, or None. ``folder`` is the pit's own."""
    stored = conn.execute(
        """SELECT attachment_id,sha256,top_cm,bottom_cm,filename FROM attachments
            WHERE site_id=? AND category=? AND pending_delete=0 ORDER BY attachment_id""",
        (site_id, LAYER)).fetchall()
    uploads = conn.execute(
        """SELECT queue_id,COALESCE(server_sha256,client_sha256),top_cm,bottom_cm,status,attachment_id
             FROM attachment_uploads WHERE site_id=? AND category=? ORDER BY queue_id""",
        (site_id, LAYER)).fetchall()

    going, stay = {}, []
    for number, digest, top, bottom, *more in [*stored, *(u for u in uploads if u[4] == "pending")]:
        to, what = where(digest, (top, bottom)), number if more[0] == "pending" else digest
        if to and to != (top, bottom):
            going[number] = (what, (top, bottom), to)
        else:
            stay.append((what, (top, bottom)))
    # One stays where it is when the same photograph is under that layer already,
    # or when the layer has all it can hold.
    while True:
        taken, count = set(stay), Counter(at for _what, at in stay)
        for number, (what, at, to) in going.items():
            if (what, to) in taken or count[to] >= STRAT_PER_LAYER:
                break
            taken.add((what, to))
            count[to] += 1
        else:
            break
        del going[number]
        stay.append((what, at))

    places = {row[0]: target_relpath(LAYER, *row[2:]).lower() for row in stored}
    used = set(places.values())     # an old place is not free yet: the file is still there
    moved = [row for row in stored if row[0] in going]
    for number, *_ in moved:        # out of the way first: two layers can change places
        conn.execute("UPDATE attachments SET top_cm=?,bottom_cm=NULL WHERE attachment_id=?",
                     (-1000 - number, number))
    for number, _digest, _top, _bottom, name in moved:
        to, (stem, suffix), n = going[number][2], os.path.splitext(name), 1
        while True:
            place = target_relpath(LAYER, *to, name)
            if place.lower() == places[number] or not (
                    place.lower() in used or os.path.lexists(Path(folder) / place)):
                break
            n += 1
            name = f"{stem}-{n}{suffix}"
        used.add(place.lower())
        conn.execute("UPDATE attachments SET filename=?,top_cm=?,bottom_cm=? WHERE attachment_id=?",
                     (name, *to, number))
    # What is still to arrive goes along, and so does the note of one deleted here.
    for queue_id, digest, top, bottom, status, number in uploads:
        to = (where(digest, (top, bottom)) if status == "cancelled"
              else going.get(queue_id if status == "pending" else number, (None, None, None))[2])
        if to:
            conn.execute("UPDATE attachment_uploads SET top_cm=?,bottom_cm=? WHERE queue_id=?",
                         (*to, queue_id))
