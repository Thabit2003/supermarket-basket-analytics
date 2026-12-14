"""
customer_segmenter.py

CustomerSegmenter: sorts members into groups of similar shoppers with k-means clustering.

Each member becomes one point described by three numbers (the classic "RFM" idea, without money
because the data has no prices):
    recency      days since their last visit (as of the last date in the data)
    frequency    how many baskets they bought
    basket size  the average number of different items per basket

k-means in plain words
    1. Put k "centres" in the space of members.
    2. Give every member to the nearest centre.
    3. Move each centre to the average of its members.
    4. Repeat 2 and 3 until nothing changes.
The three numbers are first rescaled to the same units (z-scores: how many standard deviations
above or below the average) so "days" do not drown out "baskets".

Choosing k: elbow_curve() reports the total squared distance (inertia) for k = 2..8. It always falls
as k grows; a good k is where it stops falling quickly. It is a judgement, not a proof.

The start is deterministic (the first centre is the member nearest the average, each next centre is
the member farthest from the centres so far) so the same data always gives the same segments.
Names are added by comparing a segment's average with everyone's average (frequent or not, recent
or not), so they describe the numbers instead of being invented.
"""

from datetime import date

import numpy as np

from src.errors import BasketAtlasError


class SegmentError(BasketAtlasError):
    """Raised when members cannot be segmented (too little data, bad k)."""


class CustomerSegmenter:

    FEATURES = ("recency_days", "baskets", "avg_basket_size")

    def __init__(self, repository):
        self.repository = repository

    # ------------------------------------------------------------------
    def member_table(self):
        """One row per member: id, the three features and the number of different items bought."""
        baskets = self.repository.search_baskets()
        if not baskets:
            raise SegmentError("There are no baskets to segment.")
        last = date.fromisoformat(max(b["purchase_date"] for b in baskets))
        people = {}
        for b in baskets:
            p = people.setdefault(b["member_id"], {"dates": [], "sizes": [], "items": set()})
            p["dates"].append(b["purchase_date"])
            p["sizes"].append(b["basket_size"])
            p["items"].update(b["items"])
        rows = []
        for member in sorted(people):
            p = people[member]
            rows.append({"member": member,
                         "recency_days": (last - date.fromisoformat(max(p["dates"]))).days,
                         "baskets": len(p["dates"]),
                         "avg_basket_size": round(sum(p["sizes"]) / len(p["sizes"]), 2),
                         "different_items": len(p["items"])})
        return rows

    # ------------------------------------------------------------------
    @staticmethod
    def _kmeans(points, k, max_iterations=100):
        """Returns (labels, centres, inertia). points is an n x d numpy array, already rescaled."""
        # deterministic start: nearest to the mean, then repeatedly the farthest from the chosen centres
        centres = [points[np.argmin(((points - points.mean(axis=0)) ** 2).sum(axis=1))]]
        while len(centres) < k:
            distance = np.min([((points - c) ** 2).sum(axis=1) for c in centres], axis=0)
            centres.append(points[int(np.argmax(distance))])
        centres = np.array(centres, dtype=float)

        labels = np.zeros(len(points), dtype=int)
        for _ in range(max_iterations):
            distances = ((points[:, None, :] - centres[None, :, :]) ** 2).sum(axis=2)
            new_labels = distances.argmin(axis=1)
            for j in range(k):                                  # an empty group takes the worst-fitting point
                if not (new_labels == j).any():
                    worst = int(distances[np.arange(len(points)), new_labels].argmax())
                    new_labels[worst] = j
            new_centres = np.array([points[new_labels == j].mean(axis=0) for j in range(k)])
            done = np.array_equal(new_labels, labels) and np.allclose(new_centres, centres)
            labels, centres = new_labels, new_centres
            if done:
                break
        inertia = float(((points - centres[labels]) ** 2).sum())
        return labels, centres, inertia

    def _prepare(self):
        rows = self.member_table()
        raw = np.array([[r[f] for f in self.FEATURES] for r in rows], dtype=float)
        spread = raw.std(axis=0)
        spread[spread == 0] = 1.0                                # a feature that never varies adds nothing
        return rows, raw, (raw - raw.mean(axis=0)) / spread

    def elbow_curve(self, max_k=8):
        """[{k, inertia}] for k = 2..max_k, to help choose k."""
        rows, raw, points = self._prepare()
        top = min(max_k, len(rows))
        return [{"k": k, "inertia": round(self._kmeans(points, k)[2], 1)} for k in range(2, top + 1)]

    @staticmethod
    def _name(centre, mean):
        """A plain label from how the segment's average compares with everyone's average."""
        recent = centre["recency_days"] <= mean["recency_days"]
        frequent = centre["baskets"] >= mean["baskets"]
        label = {(True, True): "Loyal regulars", (False, True): "Lapsed regulars",
                 (True, False): "Recent occasionals", (False, False): "Lapsed occasionals"}[(recent, frequent)]
        if centre["avg_basket_size"] >= mean["avg_basket_size"] * 1.15:
            label += ", big baskets"
        return label

    def segment(self, k=4):
        """Cluster the members. Returns the segments (biggest first) and which segment each member is in."""
        if not 2 <= k <= 8:
            raise SegmentError("k must be between 2 and 8.")
        rows, raw, points = self._prepare()
        if len(rows) < k:
            raise SegmentError("There are fewer members than segments.")
        labels, _, inertia = self._kmeans(points, k)
        mean = dict(zip(self.FEATURES, raw.mean(axis=0)))

        segments = []
        for j in range(k):
            chosen = raw[labels == j]
            centre = dict(zip(self.FEATURES, chosen.mean(axis=0)))
            segments.append({"id": j, "size": int(len(chosen)), "share": round(len(chosen) / len(rows) * 100, 1),
                             "name": self._name(centre, mean),
                             "recency_days": int(round(centre["recency_days"])), "baskets": round(float(centre["baskets"]), 1),
                             "avg_basket_size": round(float(centre["avg_basket_size"]), 2)})
        segments.sort(key=lambda s: (-s["size"], s["name"]))
        order = {s["id"]: n for n, s in enumerate(segments)}
        seen = {}
        for s in segments:                                       # two segments may share a name: number them
            seen[s["name"]] = seen.get(s["name"], 0) + 1
            if seen[s["name"]] > 1:
                s["name"] += f" ({seen[s['name']]})"
            s["id"] = order[s["id"]]
        members = [dict(r, segment=order[int(l)]) for r, l in zip(rows, labels)]
        return {"k": k, "inertia": round(inertia, 1), "members": len(rows), "segments": segments,
                "average": {f: round(float(mean[f]), 2) for f in self.FEATURES}, "member_segments": members}

    def segment_of(self, member_id, k=4):
        """Which segment one member belongs to."""
        result = self.segment(k)
        for row in result["member_segments"]:
            if row["member"] == member_id:
                return {"member": member_id, "segment": result["segments"][row["segment"]], "features": {
                    f: row[f] for f in self.FEATURES}}
        raise SegmentError(f"There is no member {member_id}.")
