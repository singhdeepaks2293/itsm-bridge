"""File JSON/CSV adapter + Generic-REST experimental (flat CRUD only)."""
from __future__ import annotations
import csv
import json
import os
from ..config import InstanceConfig
from ..errors import NotFound, UnsupportedOperation, WriteNotAllowed
from ..mapping import EntityProfile, VendorProfile
from ..models import ENTITY_MODELS
from .base import BaseAdapter, Result
from .mock import MockAdapter


class FileAdapter(MockAdapter):
    """JSON file of canonical records {entity: [record,...]}; CSV import for incidents.
    Writes gated like every adapter; path from instance options.path."""
    vendor_key = "file"

    def __init__(self, config: InstanceConfig, **kw):
        super().__init__(config)
        self.path = config.options.get("path", "")
        if self.path and os.path.exists(self.path) and self.path.endswith(".json"):
            with open(self.path) as fh:
                data = json.load(fh)
            for entity, rows in data.items():
                model = ENTITY_MODELS.get(entity)
                if not model:
                    continue
                for row in rows:
                    rec = model(**row)
                    self.store.setdefault(entity, {})[str(rec.external_id)] = rec

    def _flush(self):
        if not self.path or not self.path.endswith(".json"):
            return
        data = {e: [r.model_dump(mode="json") for r in recs.values()] for e, recs in self.store.items()}
        with open(self.path, "w") as fh:
            json.dump(data, fh, indent=2)

    def create(self, entity, record, **kw):
        r = super().create(entity, record, **kw)
        if not kw.get("dry_run"):
            self._flush()
        return r

    def import_csv(self, entity: str, csv_path: str) -> Result:
        model = ENTITY_MODELS[entity]
        created = []
        with open(csv_path, newline="") as fh:
            for row in csv.DictReader(fh):
                rec = model(**{k: v for k, v in row.items() if k in model.model_fields and v})
                created.append(self.create(entity, rec).record)
        return Result(records=created, meta={"imported": len(created)})


def generic_profile(options: dict) -> VendorProfile:
    """options: {entities: {incident: {endpoint, fields{canonical:vendor}, status_map, id_field}}}"""
    entities = {}
    for entity, spec in (options.get("entities") or {}).items():
        entities[entity] = EntityProfile(
            endpoint=spec["endpoint"], fields=spec.get("fields") or {},
            status_map=spec.get("status_map") or {}, id_field=spec.get("id_field", "id"),
            number_field=spec.get("number_field", "number"),
            update_method=spec.get("update_method", "PATCH"),
            list_key=spec.get("list_key"), item_key=spec.get("item_key"))
    return VendorProfile(key="generic_rest", entities=entities, notes="experimental flat CRUD only")


class GenericRestAdapter(BaseAdapter):
    vendor_key = "generic_rest"

    def __init__(self, config: InstanceConfig, **kw):
        self.profile = generic_profile(config.options)
        super().__init__(config, **kw)

    def transition(self, *a, **kw):
        raise UnsupportedOperation("generic-REST is flat CRUD only; transitions refused (experimental)",
                                   vendor=self.vendor_key)

    def add_comment(self, *a, **kw):
        raise UnsupportedOperation("generic-REST refuses journal/comment inference (experimental)",
                                   vendor=self.vendor_key)

    def decide_approval(self, *a, **kw):
        raise UnsupportedOperation("generic-REST refuses approvals (experimental)", vendor=self.vendor_key)

    def list_approvals(self, *a, **kw):
        raise UnsupportedOperation("generic-REST refuses approvals (experimental)", vendor=self.vendor_key)
