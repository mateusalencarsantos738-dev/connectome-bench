"""Focused, read-only coverage and connectivity counts for audited Codex CSVs.

SQLite spill files live in a temporary directory outside the data root. No
matrix or complete in-memory collection of neuron pairs is constructed.
"""
from __future__ import annotations

import csv
import gzip
import sqlite3
import tempfile
from pathlib import Path


def _rows(path: Path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def analyze(connections: Path, annotations: Path, threshold: int = 5) -> dict:
    """Return exact counts; threshold applies to the sum across neuropils.

    The returned coverage concerns IDs *with an annotation row*, regardless of
    whether optional type columns are populated. A synapse-weighted fraction
    counts each structural synapse once if both endpoints have annotation rows.
    """
    if type(threshold) is not int or threshold < 1:
        raise ValueError("threshold must be a positive integer")
    annotation_ids: set[str] = set()
    optional_empty = {"primary_type": 0, "additional_type(s)": 0}
    annotation_rows = 0
    for row in _rows(annotations):
        annotation_rows += 1
        annotation_ids.add(row["root_id"])
        for field in optional_empty:
            optional_empty[field] += not bool(row[field].strip())

    pre_ids: set[str] = set()
    post_ids: set[str] = set()
    rows = 0
    synapses = 0
    missing_pre_rows = missing_post_rows = missing_either_rows = 0
    missing_either_synapses = 0
    annotated_both_synapses = 0
    with tempfile.TemporaryDirectory(prefix="fafb-coverage-") as temporary:
        db = sqlite3.connect(str(Path(temporary) / "pairs.sqlite"))
        try:
            db.execute("PRAGMA journal_mode=OFF")
            db.execute("PRAGMA synchronous=OFF")
            db.execute("PRAGMA temp_store=FILE")
            db.execute("CREATE TABLE conn (pre TEXT NOT NULL, post TEXT NOT NULL, neuropil TEXT NOT NULL, syn INTEGER NOT NULL)")
            batch = []
            for row in _rows(connections):
                pre, post, neuropil = row["pre_root_id"], row["post_root_id"], row["neuropil"]
                syn = int(row["syn_count"])
                rows += 1
                synapses += syn
                pre_ids.add(pre)
                post_ids.add(post)
                missing_pre = pre not in annotation_ids
                missing_post = post not in annotation_ids
                missing_pre_rows += missing_pre
                missing_post_rows += missing_post
                missing_either_rows += missing_pre or missing_post
                missing_either_synapses += syn if missing_pre or missing_post else 0
                annotated_both_synapses += syn if not (missing_pre or missing_post) else 0
                batch.append((pre, post, neuropil, syn))
                if len(batch) == 10000:
                    db.executemany("INSERT INTO conn VALUES (?,?,?,?)", batch)
                    batch.clear()
            if batch:
                db.executemany("INSERT INTO conn VALUES (?,?,?,?)", batch)
            db.commit()
            db.execute("CREATE INDEX conn_triple ON conn(pre, post, neuropil)")
            triples = db.execute("SELECT COUNT(*) FROM (SELECT 1 FROM conn GROUP BY pre, post, neuropil)").fetchone()[0]
            db.execute("CREATE TABLE pairs AS SELECT pre, post, SUM(syn) AS syn FROM conn GROUP BY pre, post")
            db.execute("DROP TABLE conn")
            db.execute("CREATE UNIQUE INDEX pair_ids ON pairs(pre, post)")
            pair_count, above_threshold, pair_syn_sum, pair_syn_min = db.execute(
                "SELECT COUNT(*), SUM(syn >= ?), SUM(syn), MIN(syn) FROM pairs", (threshold,)
            ).fetchone()
            reciprocal = db.execute(
                "SELECT COUNT(*) FROM pairs p JOIN pairs q ON p.pre=q.post AND p.post=q.pre WHERE p.pre < p.post"
            ).fetchone()[0]
            self_pairs = db.execute("SELECT COUNT(*) FROM pairs WHERE pre=post").fetchone()[0]
            pair_distribution = dict(db.execute(
                "SELECT CASE WHEN syn=1 THEN '1' WHEN syn<5 THEN '2-4' "
                "WHEN syn<10 THEN '5-9' WHEN syn<50 THEN '10-49' "
                "WHEN syn<100 THEN '50-99' ELSE '100+' END, COUNT(*) "
                "FROM pairs GROUP BY 1"
            ).fetchall())
        finally:
            db.close()

    connection_ids = pre_ids | post_ids
    only_connections = connection_ids - annotation_ids
    only_annotations = annotation_ids - connection_ids
    shared = connection_ids & annotation_ids
    missing_pre_ids = only_connections & pre_ids
    missing_post_ids = only_connections & post_ids
    return {
        "annotation_rows": annotation_rows,
        "annotation_ids": len(annotation_ids),
        "annotation_optional_empty": optional_empty,
        "connection_rows": rows,
        "connection_ids": len(connection_ids),
        "pre_ids": len(pre_ids),
        "post_ids": len(post_ids),
        "shared_ids": len(shared),
        "only_connection_ids": len(only_connections),
        "only_annotation_ids": len(only_annotations),
        "missing_annotation_pre_ids": len(missing_pre_ids),
        "missing_annotation_post_ids": len(missing_post_ids),
        "missing_annotation_pre_only_ids": len(missing_pre_ids - post_ids),
        "missing_annotation_post_only_ids": len(missing_post_ids - pre_ids),
        "missing_annotation_both_sides_ids": len(missing_pre_ids & missing_post_ids),
        "missing_annotation_pre_rows": missing_pre_rows,
        "missing_annotation_post_rows": missing_post_rows,
        "missing_annotation_either_rows": missing_either_rows,
        "synapses_in_rows_with_missing_annotation": missing_either_synapses,
        "synapses_with_both_endpoints_annotated": annotated_both_synapses,
        "annotation_id_coverage": len(shared) / len(connection_ids) if connection_ids else None,
        "annotation_synapse_coverage_both_endpoints": annotated_both_synapses / synapses if synapses else None,
        "distinct_pre_post_neuropil_triples": triples,
        "duplicate_triple_rows": rows - triples,
        "distinct_directed_pairs": pair_count,
        "reciprocal_unordered_pair_count": reciprocal,
        "self_pairs": self_pairs,
        "directed_pairs_sum_at_least_threshold": above_threshold,
        "threshold": threshold,
        "pair_syn_count_distribution": pair_distribution,
        "syn_count_sum": synapses,
        "pair_syn_count_sum": pair_syn_sum,
        "pair_syn_count_min": pair_syn_min,
    }
