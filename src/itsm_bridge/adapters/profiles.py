"""Per-vendor endpoint/status/field profiles (docs-derived, docs_synthetic).

Profiles are data, not claims: verification_state stays docs_synthetic and
production_auth stays False until a real instance is tested (M6). Endpoint and
field names follow each vendor's public API documentation as retrieved
2026-12-16; instance config can override field mappings for customised tenants.
"""
from __future__ import annotations
from ..mapping import EntityProfile, VendorProfile

STD_FIELDS = {"title": "title", "description": "description", "status": "status",
              "priority": "priority", "impact": "impact", "urgency": "urgency",
              "category": "category", "subcategory": "subcategory",
              "closure_code": "closure_code", "closure_notes": "closure_notes",
              "opened_at": "created_at", "updated_at": "updated_at",
              "requester": "requester_id", "assignee": "assignee_id",
              "assignment_group": "assignment_group", "external_ref": "external_ref"}
STD_STATUS = {"new": "new", "open": "new", "assigned": "assigned", "in_progress": "in_progress",
              "pending": "on_hold", "on_hold": "on_hold", "resolved": "resolved",
              "closed": "closed", "cancelled": "cancelled", "canceled": "cancelled"}
CHANGE_STATUS = {"new": "new", "assess": "assess", "authorize": "authorize", "scheduled": "scheduled",
                 "implement": "implement", "review": "review", "closed": "closed", "cancelled": "cancelled"}
PROBLEM_STATUS = {"new": "new", "assess": "assess", "root_cause": "root_cause", "known_error": "known_error",
                  "resolved": "resolved", "closed": "closed", "cancelled": "cancelled"}
APPROVAL_STATUS = {"requested": "requested", "pending": "requested", "approved": "approved",
                   "rejected": "rejected", "not_required": "not_required", "cancelled": "cancelled"}


def _status_for(entity, base):
    return {"change": CHANGE_STATUS, "problem": PROBLEM_STATUS, "approval": APPROVAL_STATUS}.get(entity, base)


def std_profile(key, paths: dict[str, str], *, fields=None, status=None, update="PATCH",
                id_field="id", number_field="number", list_key=None, item_key=None,
                rich="plain", pagination="offset", delete_mode="hard", supports_delete=True,
                comment=None, approval=None, dedupe=None, extra=None, notes=""):
    entities = {}
    for entity, path in paths.items():
        f = dict(fields or STD_FIELDS)
        if entity == "change":
            f.update({"change_type": f.get("change_type", "change_type"), "risk": f.get("risk", "risk"),
                      "planned_start": f.get("planned_start", "planned_start"),
                      "planned_end": f.get("planned_end", "planned_end"),
                      "implementation_plan": f.get("implementation_plan", "implementation_plan"),
                      "backout_plan": f.get("backout_plan", "backout_plan")})
        if entity == "problem":
            f.update({"workaround": f.get("workaround", "workaround"), "root_cause": f.get("root_cause", "root_cause")})
        if entity == "approval":
            f = {"status": f.get("status", "status"), "comments": f.get("comments", "comments"),
                 "approver": f.get("approver", "approver_id"), "decided_at": f.get("decided_at", "decided_at")}
        entities[entity] = EntityProfile(
            endpoint=path, fields=f, status_map=_status_for(entity, status or STD_STATUS),
            id_field=id_field, number_field=number_field, update_method=update,
            list_key=list_key, item_key=item_key, rich_format=rich,
            comment_endpoint=comment, approval_endpoint=approval,
            dedupe_field=dedupe, delete_mode=delete_mode, supports_delete=supports_delete)
    if extra:
        for entity, kw in extra.items():
            for k, v in kw.items():
                setattr(entities[entity], k, v)
    return VendorProfile(key=key, entities=entities, pagination=pagination, notes=notes)


SN_FIELDS = {"title": "short_description", "description": "description", "status": "state",
             "priority": "priority", "impact": "impact", "urgency": "urgency", "category": "category",
             "subcategory": "subcategory", "closure_code": "close_code", "closure_notes": "close_notes",
             "hold_reason": "hold_reason", "opened_at": "sys_created_on", "updated_at": "sys_updated_on",
             "requester": "caller_id", "assignee": "assigned_to", "assignment_group": "assignment_group",
             "external_ref": "correlation_id", "risk": "risk", "change_type": "type",
             "planned_start": "start_date", "planned_end": "end_date",
             "implementation_plan": "implementation_plan", "backout_plan": "backout_plan",
             "workaround": "workaround", "root_cause": "root_cause", "comments": "comments",
             "approver": "approver", "decided_at": "sys_updated_on"}
SN_INCIDENT_STATUS = {"1": "new", "2": "in_progress", "3": "on_hold", "6": "resolved", "7": "closed", "8": "cancelled"}
SN_CHANGE_STATUS = {"-5": "new", "-4": "assess", "-3": "authorize", "-2": "scheduled",
                    "-1": "implement", "0": "review", "3": "closed", "4": "cancelled"}
SN_PROBLEM_STATUS = {"1": "new", "2": "root_cause", "3": "known_error", "4": "resolved", "7": "closed", "8": "cancelled",
                     "101": "new", "102": "assess", "103": "root_cause", "104": "known_error",
                     "106": "resolved", "107": "closed", "108": "cancelled"}
SN_APPROVAL_STATUS = {"requested": "requested", "approved": "approved", "rejected": "rejected",
                      "not_required": "not_required", "not_yet_requested": "requested"}

JSM_FIELDS = {"title": "summary", "description": "description", "status": "status",
              "priority": "priority", "category": "category", "opened_at": "created",
              "updated_at": "updated", "requester": "reporter", "assignee": "assignee",
              "external_ref": "external_ref", "comments": "comment", "approver": "approver"}
FRESHSERVICE_FIELDS = {"title": "subject", "description": "description", "status": "status",
                       "priority": "priority", "impact": "impact", "urgency": "urgency",
                       "category": "category", "subcategory": "sub_category",
                       "closure_notes": "resolution_notes", "opened_at": "created_at",
                       "updated_at": "updated_at", "requester": "requester_id", "assignee": "responder_id",
                       "assignment_group": "group_id", "external_ref": "external_ref",
                       "risk": "risk", "change_type": "change_type",
                       "planned_start": "planned_start_date", "planned_end": "planned_end_date",
                       "implementation_plan": "implementation_plan", "backout_plan": "backout_plan",
                       "workaround": "workaround", "root_cause": "root_cause"}
FS_TICKET_STATUS = {"2": "new", "3": "in_progress", "4": "resolved", "5": "closed", "6": "on_hold", "7": "cancelled"}
FS_CHANGE_STATUS = {"1": "new", "2": "assess", "3": "authorize", "4": "scheduled", "5": "implement",
                    "6": "closed", "7": "cancelled"}
GLPI_FIELDS = {"title": "name", "description": "content", "status": "status", "priority": "priority",
               "impact": "impact", "urgency": "urgency", "category": "itilcategories_id",
               "opened_at": "date", "updated_at": "date_mod", "requester": "users_id_recipient",
               "assignee": "users_id_assign", "assignment_group": "groups_id_assign",
               "external_ref": "external_ref", "closure_notes": "solution"}
GLPI_STATUS = {"1": "new", "2": "assigned", "3": "in_progress", "4": "on_hold", "5": "resolved", "6": "closed"}


def _servicenow():
    p = std_profile("servicenow",
                    {"incident": "/api/now/table/incident", "problem": "/api/now/table/problem",
                     "change": "/api/now/table/change_request", "task": "/api/now/table/sc_task",
                     "service_request": "/api/now/table/sc_request", "requested_item": "/api/now/table/sc_req_item",
                     "fulfillment_task": "/api/now/table/sc_task", "approval": "/api/now/table/sysapproval_approver",
                     "knowledge_article": "/api/now/table/kb_knowledge", "catalog_item": "/api/now/table/sc_cat_item"},
                    fields=SN_FIELDS, id_field="sys_id", list_key="result", item_key="result",
                    dedupe="correlation_id", delete_mode="hard",
                    comment="/api/now/table/sys_journal_field", approval="/api/now/table/sysapproval_approver")
    p.entities["incident"].status_map = SN_INCIDENT_STATUS
    p.entities["change"].status_map = SN_CHANGE_STATUS
    p.entities["problem"].status_map = SN_PROBLEM_STATUS
    p.entities["approval"].status_map = SN_APPROVAL_STATUS
    for e in ("incident", "problem", "change"):
        p.entities[e].derived_fields = {"priority"}  # impact x urgency lookup, frequently read-only
        p.entities[e].search_fields = {"status", "priority", "title", "updated_at", "assignee", "assignment_group", "external_ref"}
    p.notes = "Table API; sysparm_query search; priority derived; Basic auth needs snc_basic_auth_api_access role on new instances; change create sets chg_model per type"
    return p


def _jsm(key, rich, version_note):
    p = std_profile(key,
                    {"incident": "/rest/servicedeskapi/request", "service_request": "/rest/servicedeskapi/request",
                     "change": "/rest/servicedeskapi/request", "problem": "/rest/servicedeskapi/request",
                     "task": "/rest/api/3/issue" if key == "jsm_cloud" else "/rest/api/2/issue",
                     "approval": "/rest/servicedeskapi/request/{id}/approval"},
                    fields=JSM_FIELDS, id_field="issueId", number_field="issueKey", rich=rich,
                    list_key="values", comment="/rest/servicedeskapi/request/{id}/comment",
                    approval="/rest/servicedeskapi/request/{id}/approval/{approval_id}",
                    notes=version_note)
    for e in p.entities.values():
        e.key_field = "issueKey"
        e.person_field_style = "object"
        e.search_fields = {"status", "title", "updated_at", "assignee"}
        e.transition_endpoint = ("/rest/api/3/issue/{id}/transitions" if key == "jsm_cloud"
                                 else "/rest/api/2/issue/{id}/transitions")
    p.entities["approval"].status_map = {"pending": "requested", "approved": "approved", "declined": "rejected"}
    p.pagination = "start_limit"
    return p


def _freshservice():
    p = std_profile("freshservice",
                    {"incident": "/api/v2/tickets", "service_request": "/api/v2/tickets",
                     "problem": "/api/v2/problems", "change": "/api/v2/changes", "task": "/api/v2/tickets/{id}/tasks"},
                    fields=FRESHSERVICE_FIELDS, update="PUT", id_field="id", number_field="id",
                    list_key=None, comment="/api/v2/tickets/{id}/notes",
                    approval="/api/v2/changes/{id}/approvals")
    p.entities["incident"].status_map = FS_TICKET_STATUS
    p.entities["service_request"].status_map = FS_TICKET_STATUS
    p.entities["change"].status_map = FS_CHANGE_STATUS
    p.entities["problem"].status_map = {"1": "new", "2": "assess", "3": "root_cause", "4": "resolved", "5": "closed"}
    for e in p.entities.values():
        e.priority_map = {"1": 4, "2": 3, "3": 2, "4": 1}  # Freshservice 1=low..4=urgent -> canonical 1=highest
    p.pagination = "page"
    return p


def _glpi(key="glpi", prefix="/api.php/v2"):
    p = std_profile(key,
                    {"incident": f"{prefix}/Ticket", "problem": f"{prefix}/Problem",
                     "change": f"{prefix}/Change", "task": f"{prefix}/TicketTask",
                     "service_request": f"{prefix}/Ticket", "knowledge_article": f"{prefix}/KnowbaseItem"},
                    fields=GLPI_FIELDS, update="PUT", id_field="id", number_field="id",
                    comment=f"{prefix}/Ticket/{{id}}/ITILFollowup", delete_mode="soft")
    for e in p.entities.values():
        e.status_map = GLPI_STATUS
    p.notes = "session token auth; PUT update -> read-modify-write"
    return p


PROFILES: dict[str, VendorProfile] = {}


def _add(p):
    PROFILES[p.key] = p


_add(_servicenow())
_add(_jsm("jsm_cloud", "adf", "Cloud: servicedeskapi + REST v3, ADF, accountId"))
_add(_jsm("jsm_dc", "plain", "Data Center: servicedeskapi + REST v2, plain/wiki text, username"))
_add(_freshservice())
_add(_glpi())
_add(_glpi("glpi_legacy", "/apirest.php"))

# Broad waves: shared REST engine + per-vendor profiles.
_BROAD = [
    # key, path-prefix, entity paths, kwargs
    ("bmc_helix", {"incident": "/api/arsys/v1/entry/HPD:Help Desk", "problem": "/api/arsys/v1/entry/PBM:Problem Investigation",
                   "change": "/api/arsys/v1/entry/CHG:Infrastructure Change", "task": "/api/arsys/v1/entry/TMS:Task",
                   "service_request": "/api/arsys/v1/entry/SRM:Request", "approval": "/api/arsys/v1/entry/AP:Detail"},
     dict(id_field="Request ID", list_key="entries", item_key="values", comment="/api/arsys/v1/entry/HPD:WorkLog",
          notes="AR forms; create via interface forms in deep subclass")),
    ("bmc_ar_onprem", {"incident": "/api/arsys/v1/entry/HPD:Help Desk", "problem": "/api/arsys/v1/entry/PBM:Problem Investigation",
                       "change": "/api/arsys/v1/entry/CHG:Infrastructure Change", "task": "/api/arsys/v1/entry/TMS:Task"},
     dict(id_field="Request ID", list_key="entries")),
    ("bmc_remedyforce", {"incident": "/services/data/v59.0/sobjects/BMCServiceDesk__Incident__c",
                         "change": "/services/data/v59.0/sobjects/BMCServiceDesk__Change_Request__c",
                         "problem": "/services/data/v59.0/sobjects/BMCServiceDesk__Problem__c",
                         "task": "/services/data/v59.0/sobjects/Task"}, dict(id_field="Id", list_key="records")),
    ("bmc_footprints", {"incident": "/api/tickets", "problem": "/api/problems", "change": "/api/changes", "task": "/api/tasks"}, {}),
    ("bmc_trackit", {"incident": "/api/tickets", "task": "/api/tasks"}, {}),
    ("ivanti_neurons", {"incident": "/api/odata/businessobject/incidents", "problem": "/api/odata/businessobject/problems",
                        "change": "/api/odata/businessobject/changes", "task": "/api/odata/businessobject/tasks",
                        "service_request": "/api/odata/businessobject/servicereqs",
                        "approval": "/api/odata/businessobject/approvals"},
     dict(id_field="RecId", number_field="IncidentNumber", list_key="value",
          comment="/api/odata/businessobject/journals")),
    ("ivanti_heat", {"incident": "/api/odata/businessobject/incidents", "problem": "/api/odata/businessobject/problems",
                     "change": "/api/odata/businessobject/changes", "task": "/api/odata/businessobject/tasks"},
     dict(id_field="RecId", list_key="value")),
    ("cherwell", {"incident": "/api/V1/getbusinessobject", "problem": "/api/V1/getbusinessobject",
                  "change": "/api/V1/getbusinessobject", "task": "/api/V1/getbusinessobject"},
     dict(notes="business-object API; object name in payload, profile-level only")),
    ("opentext_smax", {"incident": "/rest/{tenant}/ems/Incident", "problem": "/rest/{tenant}/ems/Problem",
                       "change": "/rest/{tenant}/ems/Change", "task": "/rest/{tenant}/ems/Task",
                       "service_request": "/rest/{tenant}/ems/Request"}, dict(id_field="Id", list_key="entities")),
    ("opentext_sm", {"incident": "/SM/9/rest/incidents", "problem": "/SM/9/rest/rootcauses",
                     "change": "/SM/9/rest/changes", "task": "/SM/9/rest/changetasks",
                     "service_request": "/SM/9/rest/interactions"}, dict(id_field="IncidentID", list_key="content")),
    ("broadcom_ca_sdm", {"incident": "/caisd-rest/in", "problem": "/caisd-rest/pr", "change": "/caisd-rest/chg",
                         "task": "/caisd-rest/tsk", "service_request": "/caisd-rest/cr"}, dict(id_field="@id")),
    ("ifs_assyst", {"incident": "/assystREST/v2/events", "problem": "/assystREST/v2/events",
                    "change": "/assystREST/v2/events", "task": "/assystREST/v2/tasks"}, {}),
    ("easyvista", {"incident": "/api/v1/requests", "problem": "/api/v1/problems", "change": "/api/v1/changes"}, {}),
    ("alemba", {"incident": "/api/incidents", "problem": "/api/problems", "change": "/api/changes"}, {}),
    ("hornbill", {"incident": "/api/apps/com.hornbill.servicemanager/incidents",
                  "problem": "/api/apps/com.hornbill.servicemanager/problems",
                  "change": "/api/apps/com.hornbill.servicemanager/changes"}, {}),
    ("agiloft", {"incident": "/api/v1/incidents", "problem": "/api/v1/problems", "change": "/api/v1/changes"}, {}),
    ("efecte", {"incident": "/api/itsm/incidents", "problem": "/api/itsm/problems", "change": "/api/itsm/changes"}, {}),
    ("marval_msm", {"incident": "/api/requests", "problem": "/api/problems", "change": "/api/changes"}, {}),
    ("ibm_control_desk", {"incident": "/maximo/api/os/mxsr", "problem": "/maximo/api/os/mxproblem",
                          "change": "/maximo/api/os/mxchange", "task": "/maximo/api/os/mxwo"},
     dict(id_field="ticketid", list_key="member")),
    ("sap_cloud_alm", {"incident": "/api/calm-itsm/v1/incidents", "change": "/api/calm-itsm/v1/changes",
                       "task": "/api/calm-itsm/v1/tasks"}, {}),
    ("manageengine_sdp_cloud", {"incident": "/api/v3/requests", "problem": "/api/v3/problems",
                                "change": "/api/v3/changes", "task": "/api/v3/tasks",
                                "service_request": "/api/v3/requests"},
     dict(list_key="requests", comment="/api/v3/requests/{id}/notes")),
    ("manageengine_sdp_onprem", {"incident": "/api/v3/requests", "problem": "/api/v3/problems",
                                 "change": "/api/v3/changes", "task": "/api/v3/tasks"}, dict(list_key="requests")),
    ("manageengine_sdp_msp", {"incident": "/api/v3/requests", "problem": "/api/v3/problems",
                              "change": "/api/v3/changes"}, dict(list_key="requests")),
    ("zendesk_employee", {"incident": "/api/v2/tickets", "problem": "/api/v2/tickets",
                          "task": "/api/v2/tickets", "service_request": "/api/v2/tickets"},
     dict(list_key="tickets", item_key="ticket", delete_mode="soft",
          comment="/api/v2/tickets/{id}/comments", notes="4-level priority low/normal/high/urgent")),
    ("zendesk_support", {"incident": "/api/v2/tickets", "task": "/api/v2/tickets"},
     dict(list_key="tickets", item_key="ticket", delete_mode="soft")),
    ("solarwinds_service_desk", {"incident": "/api/v1/incidents", "problem": "/api/v1/problems",
                                 "change": "/api/v1/changes", "task": "/api/v1/tasks"}, {}),
    ("solarwinds_whd", {"incident": "/helpdesk/WebObjects/Helpdesk.woa/ra/Tickets",
                        "task": "/helpdesk/WebObjects/Helpdesk.woa/ra/Tasks"}, dict(list_key=None)),
    ("sysaid", {"incident": "/api/v1/service-records", "problem": "/api/v1/service-records",
                "change": "/api/v1/service-records", "task": "/api/v1/service-records"}, {}),
    ("halo_itsm", {"incident": "/api/Tickets", "problem": "/api/Tickets", "change": "/api/Tickets",
                   "task": "/api/Tickets"}, dict(id_field="id", list_key="tickets")),
    ("topdesk", {"incident": "/tas/api/incidents", "problem": "/tas/api/problems",
                 "change": "/tas/api/operatorChanges", "task": "/tas/api/incidents"},
     dict(id_field="id", number_field="number", update="PUT")),
    ("invgate", {"incident": "/api/v1/incidents", "problem": "/api/v1/problems", "change": "/api/v1/changes"}, {}),
    ("teamdynamix", {"incident": "/TDWebApi/api/tickets", "problem": "/TDWebApi/api/tickets",
                     "change": "/TDWebApi/api/tickets", "task": "/TDWebApi/api/tickets"}, dict(id_field="ID")),
    ("xurrent", {"incident": "/requests", "problem": "/problems", "change": "/changes", "task": "/tasks"},
     dict(notes="GraphQL-first; REST profile + graphql_query() builder in adapter")),
    ("itop", {"incident": "/webservices/rest.php", "problem": "/webservices/rest.php",
              "change": "/webservices/rest.php", "service_request": "/webservices/rest.php"},
     dict(notes="REST/JSON operation envelope; class in payload")),
    ("zammad", {"incident": "/api/v1/tickets", "task": "/api/v1/tickets", "service_request": "/api/v1/tickets"},
     dict(comment="/api/v1/ticket_articles")),
    ("znuny", {"incident": "/otrs/nph-genericinterface.pl/Webservice/Ticket",
               "task": "/otrs/nph-genericinterface.pl/Webservice/Ticket"},
     dict(notes="GenericInterface admin-configured operations; discover required")),
    ("otobo", {"incident": "/otobo/nph-genericinterface.pl/Webservice/Ticket",
               "task": "/otobo/nph-genericinterface.pl/Webservice/Ticket"}, {}),
    ("otrs", {"incident": "/otrs/nph-genericinterface.pl/Webservice/Ticket",
              "task": "/otrs/nph-genericinterface.pl/Webservice/Ticket"}, {}),
    ("request_tracker", {"incident": "/REST/2.0/tickets", "task": "/REST/2.0/tickets"},
     dict(list_key="items")),
    ("frappe_helpdesk", {"incident": "/api/resource/HD Ticket", "task": "/api/resource/HD Ticket"},
     dict(id_field="name", list_key="data", item_key="data")),
]
for _key, _paths, _kw in _BROAD:
    _add(std_profile(_key, _paths, **_kw))

# Zendesk priority words -> canonical (urgent=1 .. low=4; canonical 5 unused, no coercion)
for _k in ("zendesk_employee", "zendesk_support"):
    for _e in PROFILES[_k].entities.values():
        _e.priority_map = {"urgent": 1, "high": 2, "normal": 3, "low": 4}
        _e.fields = {**_e.fields, "title": "subject", "description": "description",
                     "status": "status", "priority": "priority"}
        _e.status_map = {"new": "new", "open": "in_progress", "pending": "on_hold",
                         "hold": "on_hold", "solved": "resolved", "closed": "closed", "deleted": "cancelled"}

# osTicket: create-only partial profile
_ost = std_profile("osticket", {"incident": "/api/tickets.json"}, supports_delete=False,
                   notes="create-only official API")
_ost.entities["incident"].search_fields = set()
PROFILES["osticket"] = _ost
