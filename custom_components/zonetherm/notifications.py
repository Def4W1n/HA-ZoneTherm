"""Notification discovery, resolution, and dispatch for ZoneTherm."""

from __future__ import annotations

from datetime import datetime
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util, slugify

from .const import (
    CONF_APARTMENT_ID,
    CONF_APARTMENT_NAME,
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    DEFAULT_NOTIFICATION_DASHBOARD_URL,
    LOW_BATTERY_ALERT_PERCENT,
    LOW_BATTERY_CLEAR_PERCENT,
    LOW_BATTERY_CRITICAL_PERCENT,
    NOTIF_CAT_CRITICAL,
    NOTIF_CAT_LIVE_HEATING,
    NOTIF_CAT_WARNINGS,
    NOTIF_SCOPE_APARTMENT,
    NOTIF_SCOPE_HOUSE,
    resolve_zone_battery_entities,
)

_LOGGER = logging.getLogger(__name__)

DEFAULT_NOTIFICATION_SETTINGS: dict[str, Any] = {
    "enabled": True,
    "scope": NOTIF_SCOPE_HOUSE,
    "dashboard_url": DEFAULT_NOTIFICATION_DASHBOARD_URL,
    "house_rules": [],
    "apartment_rules": {},
}

_ANDROID_KEYWORDS = (
    "android",
    "samsung",
    "pixel",
    "google",
    "xiaomi",
    "redmi",
    "poco",
    "oneplus",
    "huawei",
    "honor",
    "motorola",
    "sony",
    "oppo",
    "realme",
    "nothing",
    "fairphone",
    "lenovo",
)
_IOS_KEYWORDS = ("iphone", "ipad", "ipod", "ios", "apple")


def _detect_platform(
    service_name: str,
    manufacturer: str | None = None,
    model: str | None = None,
) -> str:
    """Detect whether a mobile_app notify target runs iOS or Android."""
    haystack = " ".join(
        part.lower()
        for part in (service_name, manufacturer or "", model or "")
        if part
    )
    if any(k in haystack for k in _IOS_KEYWORDS):
        return "ios"
    if any(k in haystack for k in _ANDROID_KEYWORDS):
        return "android"
    return "unknown"


def _normalize_rule(raw: Any) -> dict[str, Any] | None:
    """Normalize a single recipient notification rule entry."""
    if not isinstance(raw, dict):
        return None
    target_id = str(raw.get("target_id") or "").strip()
    if not target_id:
        return None
    return {
        "target_id": target_id,
        NOTIF_CAT_LIVE_HEATING: bool(raw.get(NOTIF_CAT_LIVE_HEATING, False)),
        NOTIF_CAT_WARNINGS: bool(raw.get(NOTIF_CAT_WARNINGS, False)),
        NOTIF_CAT_CRITICAL: bool(raw.get(NOTIF_CAT_CRITICAL, False)),
    }


def normalize_notification_settings(raw: Any) -> dict[str, Any]:
    """Normalize persisted notification configuration into canonical structure."""
    if not isinstance(raw, dict):
        return {
            "enabled": True,
            "scope": NOTIF_SCOPE_HOUSE,
            "dashboard_url": DEFAULT_NOTIFICATION_DASHBOARD_URL,
            "house_rules": [],
            "apartment_rules": {},
        }

    scope = str(raw.get("scope") or NOTIF_SCOPE_HOUSE)
    if scope not in (NOTIF_SCOPE_HOUSE, NOTIF_SCOPE_APARTMENT):
        scope = NOTIF_SCOPE_HOUSE

    dash_url = str(raw.get("dashboard_url") or DEFAULT_NOTIFICATION_DASHBOARD_URL).strip()
    if not dash_url:
        dash_url = DEFAULT_NOTIFICATION_DASHBOARD_URL
    elif not dash_url.startswith(("http://", "https://", "/")):
        dash_url = f"/{dash_url}"

    house_rules: list[dict[str, Any]] = []
    seen_house: set[str] = set()
    for item in raw.get("house_rules") or []:
        norm = _normalize_rule(item)
        if norm and norm["target_id"] not in seen_house:
            seen_house.add(norm["target_id"])
            house_rules.append(norm)

    apt_rules: dict[str, list[dict[str, Any]]] = {}
    raw_apt_map = raw.get("apartment_rules") or {}
    if isinstance(raw_apt_map, dict):
        for aid, items in raw_apt_map.items():
            if not aid:
                continue
            cleaned_list: list[dict[str, Any]] = []
            seen_apt: set[str] = set()
            for item in items or []:
                norm = _normalize_rule(item)
                if norm and norm["target_id"] not in seen_apt:
                    seen_apt.add(norm["target_id"])
                    cleaned_list.append(norm)
            apt_rules[str(aid)] = cleaned_list

    return {
        "enabled": bool(raw.get("enabled", True)),
        "scope": scope,
        "dashboard_url": dash_url,
        "house_rules": house_rules,
        "apartment_rules": apt_rules,
    }


def _collect_mobile_app_services(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """Collect all registered notify.mobile_app_* services with metadata."""
    notify_services = hass.services.async_services().get("notify", {})
    mobile_services = {
        svc_name: {
            "service": svc_name,
            "name": svc_name.removeprefix("mobile_app_").replace("_", " ").strip().title()
            or svc_name,
            "platform": _detect_platform(svc_name),
            "device_id": None,
        }
        for svc_name in sorted(notify_services)
        if svc_name.startswith("mobile_app_")
    }
    if not mobile_services:
        return mobile_services

    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)

    # Enrich service metadata using matching mobile_app device_tracker entities
    for ent_entry in ent_reg.entities.values():
        if ent_entry.domain != "device_tracker" or ent_entry.platform != "mobile_app":
            continue
        dev_entry = (
            dev_reg.async_get(ent_entry.device_id) if ent_entry.device_id else None
        )
        candidates: list[str] = []
        if dev_entry is not None:
            if dev_entry.name:
                candidates.append(f"mobile_app_{slugify(dev_entry.name)}")
            if dev_entry.name_by_user:
                candidates.append(f"mobile_app_{slugify(dev_entry.name_by_user)}")
        tracker_slug = ent_entry.entity_id.split(".", 1)[1]
        candidates.append(f"mobile_app_{tracker_slug}")

        matched_svc = next((c for c in candidates if c in mobile_services), None)
        if matched_svc is None:
            continue

        info = mobile_services[matched_svc]
        if dev_entry is not None:
            info["device_id"] = dev_entry.id
            info["name"] = dev_entry.name_by_user or dev_entry.name or info["name"]
            info["platform"] = _detect_platform(
                matched_svc, dev_entry.manufacturer, dev_entry.model
            )

    return mobile_services


def discover_notification_targets(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Return UI-ready list of HA Persons (with resolved phones) and standalone mobile apps."""
    mobile_services = _collect_mobile_app_services(hass)
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    by_device_id = {
        info["device_id"]: svc_name
        for svc_name, info in mobile_services.items()
        if info.get("device_id")
    }

    targets: list[dict[str, Any]] = []
    claimed_services: set[str] = set()

    for person_state in sorted(
        hass.states.async_all("person"),
        key=lambda s: str(s.name or s.entity_id).lower(),
    ):
        resolved_svcs: list[dict[str, Any]] = []
        seen_svc_names: set[str] = set()
        for tracker_id in person_state.attributes.get("device_trackers") or []:
            ent_entry = ent_reg.async_get(tracker_id)
            candidates: list[str] = []
            if ent_entry is not None and ent_entry.device_id:
                if by_dev := by_device_id.get(ent_entry.device_id):
                    candidates.append(by_dev)
                dev_entry = dev_reg.async_get(ent_entry.device_id)
                if dev_entry is not None:
                    if dev_entry.name:
                        candidates.append(f"mobile_app_{slugify(dev_entry.name)}")
                    if dev_entry.name_by_user:
                        candidates.append(f"mobile_app_{slugify(dev_entry.name_by_user)}")
            if "." in str(tracker_id):
                candidates.append(f"mobile_app_{str(tracker_id).split('.', 1)[1]}")

            for cand in candidates:
                if cand in mobile_services and cand not in seen_svc_names:
                    seen_svc_names.add(cand)
                    claimed_services.add(cand)
                    svc_info = mobile_services[cand]
                    resolved_svcs.append(
                        {
                            "service": svc_info["service"],
                            "name": svc_info["name"],
                            "platform": svc_info["platform"],
                        }
                    )

        targets.append(
            {
                "id": f"person:{person_state.entity_id}",
                "kind": "person",
                "entity_id": person_state.entity_id,
                "name": str(person_state.name or person_state.entity_id),
                "devices": resolved_svcs,
            }
        )

    for svc_name, info in mobile_services.items():
        if svc_name in claimed_services:
            continue
        targets.append(
            {
                "id": f"service:{svc_name}",
                "kind": "service",
                "entity_id": None,
                "name": info["name"],
                "devices": [
                    {
                        "service": info["service"],
                        "name": info["name"],
                        "platform": info["platform"],
                    }
                ],
            }
        )

    return targets


def resolve_target_services(
    hass: HomeAssistant,
    target_ids: list[str],
) -> list[dict[str, Any]]:
    """Resolve person:/service: target IDs to deduplicated notify services."""
    if not target_ids:
        return []
    discovered = discover_notification_targets(hass)
    by_id = {item["id"]: item for item in discovered}
    mobile_services = _collect_mobile_app_services(hass)

    resolved: list[dict[str, Any]] = []
    seen_services: set[str] = set()
    for tid in target_ids:
        if tid in by_id:
            for dev in by_id[tid]["devices"]:
                svc = dev["service"]
                if svc not in seen_services:
                    seen_services.add(svc)
                    resolved.append(dev)
        elif tid.startswith("service:"):
            svc = tid.removeprefix("service:")
            if svc in mobile_services and svc not in seen_services:
                seen_services.add(svc)
                info = mobile_services[svc]
                resolved.append(
                    {
                        "service": info["service"],
                        "name": info["name"],
                        "platform": info["platform"],
                    }
                )
    return resolved


def _is_czech(hass: HomeAssistant) -> bool:
    """Return True when Home Assistant UI language is Czech."""
    return str(getattr(hass.config, "language", "en") or "en").lower().startswith("cs")


def _build_platform_data(
    *,
    platform: str,
    tag: str,
    category: str,
    dashboard_url: str,
    started_ts: int | None = None,
) -> dict[str, Any]:
    """Construct iOS/Android compatible notification `data` payload."""
    data: dict[str, Any] = {"tag": tag}
    if platform != "android":
        data["url"] = dashboard_url
    if platform != "ios":
        data["clickAction"] = dashboard_url

    if category == NOTIF_CAT_LIVE_HEATING:
        data["live_update"] = True
        data["notification_icon"] = "mdi:fire"
        data["notification_icon_color"] = "#D4842A"
        if started_ts is not None:
            data["chronometer"] = True
            data["when"] = started_ts
            data["when_relative"] = False
        if platform != "ios":
            data["persistent"] = True
            data["sticky"] = True
            data["color"] = "#D4842A"
            data["channel"] = "ZoneTherm Live"
            data["importance"] = "low"
        if platform != "android":
            data["push"] = {"interruption-level": "active"}
        return data

    if category == NOTIF_CAT_WARNINGS:
        if platform != "ios":
            data["notification_icon"] = "mdi:alert"
            data["color"] = "#FF9800"
            data["channel"] = "ZoneTherm Warnings"
            data["importance"] = "default"
        if platform != "android":
            data["push"] = {"interruption-level": "time-sensitive"}
        return data

    # NOTIF_CAT_CRITICAL (Anti-Freeze)
    if platform != "ios":
        data["notification_icon"] = "mdi:snowflake-alert"
        data["color"] = "#FF5252"
        data["channel"] = "ZoneTherm Critical"
        data["importance"] = "high"
        data["ttl"] = 0
        data["priority"] = "high"
    if platform != "android":
        data["push"] = {
            "interruption-level": "critical",
            "sound": {"name": "default", "critical": 1, "volume": 1.0},
        }
    return data


def _format_temp_num(value: float, *, cs: bool, trim_zero: bool = False) -> str:
    """Format temperature value concisely for Czech/English mobile notifications."""
    rounded = round(float(value), 1)
    if trim_zero and abs(rounded - round(rounded)) < 0.05:
        return str(int(round(rounded)))
    txt = f"{rounded:.1f}"
    return txt.replace(".", ",") if cs else txt


def _zone_display_label(
    zone: dict[str, Any],
    *,
    apt_names: dict[str, str],
    duplicate_names: set[str],
    scope_key: str,
) -> str:
    """Return zone name, disambiguating duplicate room names with apartment prefix in house scope."""
    zid = zone[CONF_ZONE_ID]
    zname = str(zone.get(CONF_ZONE_NAME, zid))
    aid = zone.get(CONF_APARTMENT_ID)
    if scope_key == "house" and zname in duplicate_names and aid and aid in apt_names:
        return f"{apt_names[aid]} · {zname}"
    return zname


class ZoneThermNotificationManager:
    """Tracks heating, warnings, and anti-freeze state and sends mobile notifications."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize runtime notification tracking state."""
        self.hass = hass
        self._live_started: dict[str, int] = {}
        self._live_sent_services: dict[str, set[str]] = {}
        self._live_signatures: dict[str, tuple[Any, ...]] = {}
        self._live_last_sent_ts: dict[str, int] = {}
        self._warning_signatures: dict[str, set[tuple[str, str]]] = {}
        self._warning_sent_services: dict[str, set[str]] = {}
        self._critical_signatures: dict[str, set[tuple[str, str, bool]]] = {}
        self._critical_sent_services: dict[str, set[str]] = {}
        self._low_battery_zones: set[str] = set()
        self._critical_battery_zones: set[str] = set()
        self._low_temp_battery_zones: set[str] = set()
        self._critical_temp_battery_zones: set[str] = set()

    def _active_services_for_scope(
        self,
        settings: dict[str, Any],
        scope_key: str,
        category: str,
    ) -> list[dict[str, Any]]:
        """Return deduplicated mobile services enabled for scope_key and category."""
        if not settings.get("enabled", True):
            return []
        if settings.get("scope") == NOTIF_SCOPE_APARTMENT:
            if scope_key == "house":
                return []
            rules = (settings.get("apartment_rules") or {}).get(scope_key, [])
        else:
            if scope_key != "house":
                return []
            rules = settings.get("house_rules") or []
        target_ids = [
            rule["target_id"]
            for rule in rules
            if rule.get(category, False)
        ]
        return resolve_target_services(self.hass, target_ids)

    async def _async_send(
        self,
        service_name: str,
        payload: dict[str, Any],
    ) -> None:
        """Call notify.<service_name> safely without failing the coordinator."""
        if not self.hass.services.has_service("notify", service_name):
            return
        try:
            await self.hass.services.async_call(
                "notify",
                service_name,
                payload,
                blocking=False,
            )
        except Exception:  # noqa: BLE001
            _LOGGER.warning(
                "ZoneTherm failed sending notification via notify.%s",
                service_name,
                exc_info=True,
            )

    async def _async_clear_tag(self, tag: str, sent_map: dict[str, set[str]]) -> None:
        """Send clear_notification for tag to all services that received it."""
        services = sent_map.pop(tag, set())
        for svc in services:
            await self._async_send(
                svc,
                {"message": "clear_notification", "data": {"tag": tag}},
            )

    async def _async_clear_removed_services(
        self,
        tag: str,
        sent_map: dict[str, set[str]],
        keep_services: set[str],
    ) -> None:
        """Clear tag from services that were deselected while alert remained active."""
        prev = sent_map.get(tag)
        if not prev:
            return
        removed = prev - keep_services
        if not removed:
            return
        prev.difference_update(removed)
        for svc in removed:
            await self._async_send(
                svc,
                {"message": "clear_notification", "data": {"tag": tag}},
            )

    def _collect_battery_issue(
        self,
        zid: str,
        zname: str,
        entities: list[str],
        *,
        low_zones: set[str],
        critical_zones: set[str],
        code_prefix: str,
        label_cs: str,
        label_en: str,
        crit_label_cs: str,
        crit_label_en: str,
        cs: bool,
    ) -> tuple[str, str] | None:
        """Evaluate battery entities with hysteresis and return warning tuple or None."""
        bat_values: list[float] = []
        for bat_ent in entities:
            st = self.hass.states.get(bat_ent)
            if st is None or st.state in ("unknown", "unavailable"):
                continue
            try:
                bat_values.append(float(st.state))
            except (TypeError, ValueError):
                continue

        if not bat_values:
            low_zones.discard(zid)
            critical_zones.discard(zid)
            return None

        min_bat = min(bat_values)
        if min_bat >= LOW_BATTERY_CLEAR_PERCENT:
            low_zones.discard(zid)
            critical_zones.discard(zid)
            return None

        if min_bat <= LOW_BATTERY_ALERT_PERCENT or zid in low_zones:
            low_zones.add(zid)
            if min_bat <= LOW_BATTERY_CRITICAL_PERCENT or (
                min_bat < LOW_BATTERY_CLEAR_PERCENT and zid in critical_zones
            ):
                critical_zones.add(zid)
                return (
                    f"{code_prefix}_critical",
                    f"{zname}: {crit_label_cs if cs else crit_label_en} ({round(min_bat)} %)",
                )
            critical_zones.discard(zid)
            return (
                code_prefix,
                f"{zname}: {label_cs if cs else label_en} ({round(min_bat)} %)",
            )
        return None

    def _collect_zone_warning_issues(
        self,
        zone: dict[str, Any],
        *,
        display_name: str,
        sensor_disconnected: bool,
        trv_unavailable: bool,
        window_sensor_unavailable: bool,
    ) -> list[tuple[str, str]]:
        """Return (issue_code, localized_description) tuples for one room."""
        cs = _is_czech(self.hass)
        zid = zone[CONF_ZONE_ID]
        zname = display_name
        issues: list[tuple[str, str]] = []

        if sensor_disconnected:
            issues.append(
                (
                    "sensor_disconnected",
                    f"{zname}: {'Odpojený teploměr (> 15 min)' if cs else 'Temperature sensor disconnected (> 15 min)'}",
                )
            )
        if trv_unavailable:
            issues.append(
                (
                    "trv_unavailable",
                    f"{zname}: {'TRV hlavice nedostupná' if cs else 'TRV valve unavailable'}",
                )
            )
        if window_sensor_unavailable:
            issues.append(
                (
                    "window_sensor_unavailable",
                    f"{zname}: {'Okenní senzor nedostupný' if cs else 'Window sensor unavailable'}",
                )
            )

        trv_bats, temp_bats = resolve_zone_battery_entities(self.hass, zone)
        if trv_issue := self._collect_battery_issue(
            zid,
            zname,
            trv_bats,
            low_zones=self._low_battery_zones,
            critical_zones=self._critical_battery_zones,
            code_prefix="low_battery",
            label_cs="Nízká baterie hlavice",
            label_en="Low TRV battery",
            crit_label_cs="Kriticky nízká baterie hlavice",
            crit_label_en="Critically low TRV battery",
            cs=cs,
        ):
            issues.append(trv_issue)

        if temp_issue := self._collect_battery_issue(
            zid,
            zname,
            temp_bats,
            low_zones=self._low_temp_battery_zones,
            critical_zones=self._critical_temp_battery_zones,
            code_prefix="low_temp_battery",
            label_cs="Nízká baterie teploměru",
            label_en="Low thermometer battery",
            crit_label_cs="Kriticky nízká baterie teploměru",
            crit_label_en="Critically low thermometer battery",
            cs=cs,
        ):
            issues.append(temp_issue)

        return issues

    async def async_process_cycle(
        self,
        *,
        settings: dict[str, Any],
        apartments: list[dict[str, Any]],
        zones: list[dict[str, Any]],
        boiler_running_now: bool,
        dry_run: bool,
        planned_valves: dict[str, int],
        virtual_valves: dict[str, int],
        hungry_map: dict[str, bool],
        temp_failed_map: dict[str, bool],
        window_open_map: dict[str, bool],
        post_vent_map: dict[str, bool],
        anti_freeze_map: dict[str, bool],
        trv_unavailable_map: dict[str, bool],
        window_unavail_map: dict[str, bool],
        current_temps: dict[str, float | None] | None = None,
        target_temps: dict[str, float | None] | None = None,
        boiler_unavailable: bool = False,
        now_utc: datetime,
    ) -> None:
        """Evaluate live heating, warnings, and critical anti-freeze notifications."""
        cs = _is_czech(self.hass)
        norm = normalize_notification_settings(settings)
        scope_mode = norm["scope"]
        dashboard_url = norm["dashboard_url"]
        now_ts = int(now_utc.timestamp())
        cur_temp_map = current_temps or {}
        tgt_temp_map = target_temps or {}

        # Determine active scope buckets: [("house", "Dům", zones)] or [("apt_1", "Apt 1", apt_zones), ...]
        apt_names = {
            a[CONF_APARTMENT_ID]: str(a.get(CONF_APARTMENT_NAME, a[CONF_APARTMENT_ID]))
            for a in apartments
            if a.get(CONF_APARTMENT_ID)
        }
        name_counts: dict[str, int] = {}
        for z in zones:
            nm = str(z.get(CONF_ZONE_NAME, z[CONF_ZONE_ID]))
            name_counts[nm] = name_counts.get(nm, 0) + 1
        duplicate_names = {nm for nm, cnt in name_counts.items() if cnt > 1}

        if scope_mode == NOTIF_SCOPE_APARTMENT:
            buckets: list[tuple[str, str, list[dict[str, Any]]]] = [
                (
                    aid,
                    aname,
                    [z for z in zones if z.get(CONF_APARTMENT_ID) == aid],
                )
                for aid, aname in apt_names.items()
            ]
        else:
            buckets = [
                (
                    "house",
                    "Celý dům" if cs else "Whole House",
                    zones,
                )
            ]

        active_live_tags: set[str] = set()
        active_warn_tags: set[str] = set()
        active_crit_tags: set[str] = set()

        for scope_key, scope_label, scope_zones in buckets:
            live_tag = (
                "zonetherm_live_house"
                if scope_key == "house"
                else f"zonetherm_live_apt_{scope_key}"
            )
            warn_tag = (
                "zonetherm_warn_house"
                if scope_key == "house"
                else f"zonetherm_warn_apt_{scope_key}"
            )
            crit_tag = (
                "zonetherm_critical_house"
                if scope_key == "house"
                else f"zonetherm_critical_apt_{scope_key}"
            )

            # 1. Live heating notification (boiler running; in apartment mode require active open apartment valve)
            if scope_key == "house":
                live_active = boiler_running_now
            else:
                live_active = boiler_running_now and any(
                    not temp_failed_map.get(z[CONF_ZONE_ID], False)
                    and not window_open_map.get(z[CONF_ZONE_ID], False)
                    and not post_vent_map.get(z[CONF_ZONE_ID], False)
                    and planned_valves.get(z[CONF_ZONE_ID], 0) > 0
                    and (
                        virtual_valves.get(z[CONF_ZONE_ID], 0) > 0
                        or hungry_map.get(z[CONF_ZONE_ID], False)
                        or anti_freeze_map.get(z[CONF_ZONE_ID], False)
                    )
                    for z in scope_zones
                )

            if live_active:
                active_live_tags.add(live_tag)
                if live_tag not in self._live_started:
                    self._live_started[live_tag] = now_ts
                started_ts = self._live_started[live_tag]
                targets = self._active_services_for_scope(
                    norm, scope_key, NOTIF_CAT_LIVE_HEATING
                )
                target_svc_names = {t["service"] for t in targets}
                await self._async_clear_removed_services(
                    live_tag, self._live_sent_services, target_svc_names
                )
                already_sent = self._live_sent_services.setdefault(live_tag, set())

                heating_rooms: list[tuple[str, str, int, float | None, float | None]] = []
                maint_rooms: list[tuple[str, str, int, float | None, float | None]] = []
                for z in scope_zones:
                    zid = z[CONF_ZONE_ID]
                    if (
                        temp_failed_map.get(zid, False)
                        or window_open_map.get(zid, False)
                        or post_vent_map.get(zid, False)
                    ):
                        continue
                    valve = int(planned_valves.get(zid, 0))
                    is_heating = bool(
                        hungry_map.get(zid, False) or anti_freeze_map.get(zid, False)
                    )
                    label = _zone_display_label(
                        z,
                        apt_names=apt_names,
                        duplicate_names=duplicate_names,
                        scope_key=scope_key,
                    )
                    item = (
                        zid,
                        label,
                        valve,
                        cur_temp_map.get(zid),
                        tgt_temp_map.get(zid),
                    )
                    if is_heating:
                        heating_rooms.append(item)
                    elif valve > 0:
                        maint_rooms.append(item)

                heating_rooms.sort(
                    key=lambda r: (
                        -r[2],
                        -((r[4] - r[3]) if (r[3] is not None and r[4] is not None) else 0.0),
                    )
                )
                active_list = heating_rooms or maint_rooms
                sim_suffix = (" (Simulace)" if cs else " (Simulation)") if dry_run else ""
                room_cnt = len(heating_rooms)
                if room_cnt == 1:
                    title_base = (
                        f"Topí: {heating_rooms[0][1]}"
                        if cs
                        else f"Heating: {heating_rooms[0][1]}"
                    )
                elif room_cnt >= 2:
                    if cs:
                        noun = "místnosti" if 2 <= room_cnt <= 4 else "místností"
                        title_base = f"Topí {room_cnt} {noun}"
                    else:
                        title_base = f"Heating {room_cnt} rooms"
                else:
                    title_base = "Topení běží" if cs else "Heating active"
                title = (
                    f"{title_base}{sim_suffix}"
                    if scope_key == "house"
                    else f"{scope_label} · {title_base}{sim_suffix}"
                )

                def _fmt_room_line(item: tuple[str, str, int, float | None, float | None]) -> str:
                    _, lbl, v_pct, cur_t, tgt_t = item
                    if cur_t is not None and tgt_t is not None:
                        cur_s = _format_temp_num(cur_t, cs=cs)
                        tgt_s = _format_temp_num(tgt_t, cs=cs, trim_zero=True)
                        return f"{lbl}  {cur_s} → {tgt_s} °C ({v_pct} %)"
                    return f"{lbl} ({v_pct} %)"

                if active_list:
                    lines = [_fmt_room_line(r) for r in active_list[:3]]
                    if len(active_list) > 3:
                        extra = len(active_list) - 3
                        more_names = ", ".join(r[1] for r in active_list[3:5])
                        if len(active_list) > 5:
                            more_names += "…"
                        lines.append(
                            f"+{extra} další ({more_names})"
                            if cs
                            else f"+{extra} more ({more_names})"
                        )
                    message = "\n".join(lines)
                else:
                    message = "Dohřívání systému" if cs else "System heating hold"

                active_ids_sig = tuple(r[0] for r in heating_rooms)
                metric_sig = tuple(
                    (
                        r[0],
                        round(r[3] * 2) / 2 if r[3] is not None else None,
                        round(r[4], 1) if r[4] is not None else None,
                        round(r[2] / 10) * 10,
                    )
                    for r in active_list[:3]
                )
                prev_sig = self._live_signatures.get(live_tag)
                prev_rooms = prev_sig[0] if prev_sig else None
                rooms_changed = prev_rooms != active_ids_sig
                metrics_changed = prev_sig != (active_ids_sig, metric_sig, bool(dry_run))
                last_sent_ts = self._live_last_sent_ts.get(live_tag, 0)
                can_refresh_metrics = metrics_changed and (now_ts - last_sent_ts) >= 120
                missing_targets = [
                    t for t in targets if t["service"] not in already_sent
                ]

                if rooms_changed or can_refresh_metrics:
                    recipients = targets
                else:
                    recipients = missing_targets

                if recipients:
                    self._live_signatures[live_tag] = (
                        active_ids_sig,
                        metric_sig,
                        bool(dry_run),
                    )
                    self._live_last_sent_ts[live_tag] = now_ts
                    for tgt in recipients:
                        already_sent.add(tgt["service"])
                        await self._async_send(
                            tgt["service"],
                            {
                                "title": title,
                                "message": message,
                                "data": _build_platform_data(
                                    platform=tgt["platform"],
                                    tag=live_tag,
                                    category=NOTIF_CAT_LIVE_HEATING,
                                    dashboard_url=dashboard_url,
                                    started_ts=started_ts,
                                ),
                            },
                        )
            else:
                self._live_started.pop(live_tag, None)
                self._live_signatures.pop(live_tag, None)
                self._live_last_sent_ts.pop(live_tag, None)

            # 2. Bundled warnings (battery <= 20%, offline boiler/thermometer, unavailable TRV/window sensor)
            issue_sigs: set[tuple[str, str]] = set()
            issue_lines: list[str] = []
            if boiler_unavailable:
                issue_sigs.add(("__boiler__", "boiler_unavailable"))
                issue_lines.append(
                    "Kotel nedostupný (entita kotle offline)"
                    if cs
                    else "Boiler unavailable (boiler entity offline)"
                )
            for z in scope_zones:
                zid = z[CONF_ZONE_ID]
                display_name = _zone_display_label(
                    z,
                    apt_names=apt_names,
                    duplicate_names=duplicate_names,
                    scope_key=scope_key,
                )
                for code, line in self._collect_zone_warning_issues(
                    z,
                    display_name=display_name,
                    sensor_disconnected=temp_failed_map.get(zid, False),
                    trv_unavailable=trv_unavailable_map.get(zid, False),
                    window_sensor_unavailable=window_unavail_map.get(zid, False),
                ):
                    issue_sigs.add((zid, code))
                    issue_lines.append(line)

            if issue_sigs:
                active_warn_tags.add(warn_tag)
                prev_sigs = self._warning_signatures.get(warn_tag, set())
                new_issues = issue_sigs - prev_sigs
                self._warning_signatures[warn_tag] = issue_sigs
                targets = self._active_services_for_scope(
                    norm, scope_key, NOTIF_CAT_WARNINGS
                )
                target_svc_names = {t["service"] for t in targets}
                await self._async_clear_removed_services(
                    warn_tag, self._warning_sent_services, target_svc_names
                )
                already_sent = self._warning_sent_services.setdefault(warn_tag, set())
                missing_targets = [
                    t for t in targets if t["service"] not in already_sent
                ]
                if new_issues or missing_targets:
                    cnt = len(issue_lines)
                    title = (
                        f"ZoneTherm · {'Varování' if cs else 'Warning'} ({cnt})"
                        if scope_key == "house"
                        else f"ZoneTherm ({scope_label}) · {'Varování' if cs else 'Warning'} ({cnt})"
                    )
                    message = "\n".join(issue_lines[:5])
                    if len(issue_lines) > 5:
                        extra = len(issue_lines) - 5
                        message += (
                            f"\n(+{extra} další)"
                            if cs
                            else f"\n(+{extra} more)"
                        )
                    recipients = targets if new_issues else missing_targets
                    for tgt in recipients:
                        already_sent.add(tgt["service"])
                        await self._async_send(
                            tgt["service"],
                            {
                                "title": title,
                                "message": message,
                                "data": _build_platform_data(
                                    platform=tgt["platform"],
                                    tag=warn_tag,
                                    category=NOTIF_CAT_WARNINGS,
                                    dashboard_url=dashboard_url,
                                ),
                            },
                        )
            else:
                self._warning_signatures.pop(warn_tag, None)

            # 3. Critical Anti-Freeze notification (with temperature and open-window warning)
            frozen_entries: list[tuple[str, str, str, bool]] = []
            for z in scope_zones:
                zid = z[CONF_ZONE_ID]
                if not anti_freeze_map.get(zid, False):
                    continue
                display_name = _zone_display_label(
                    z,
                    apt_names=apt_names,
                    duplicate_names=duplicate_names,
                    scope_key=scope_key,
                )
                cur_t = cur_temp_map.get(zid)
                t_str = _format_temp_num(cur_t, cs=cs) if cur_t is not None else ""
                is_win_open = bool(
                    window_open_map.get(zid, False) or post_vent_map.get(zid, False)
                )
                frozen_entries.append((zid, display_name, t_str, is_win_open))

            if frozen_entries:
                active_crit_tags.add(crit_tag)
                crit_sigs = {(zid, t_str, w_open) for zid, _, t_str, w_open in frozen_entries}
                prev_crit = self._critical_signatures.get(crit_tag, set())
                new_crit = {(zid, w_open) for zid, _, _, w_open in frozen_entries} - {
                    (zid, w_open) for zid, _, w_open in prev_crit
                }
                self._critical_signatures[crit_tag] = crit_sigs
                targets = self._active_services_for_scope(
                    norm, scope_key, NOTIF_CAT_CRITICAL
                )
                target_svc_names = {t["service"] for t in targets}
                await self._async_clear_removed_services(
                    crit_tag, self._critical_sent_services, target_svc_names
                )
                already_sent = self._critical_sent_services.setdefault(crit_tag, set())
                missing_targets = [
                    t for t in targets if t["service"] not in already_sent
                ]
                if new_crit or missing_targets:
                    title = (
                        f"{'KRITICKÉ · Ochrana proti mrazu' if cs else 'CRITICAL · Anti-Freeze'}"
                        if scope_key == "house"
                        else f"{'KRITICKÉ' if cs else 'CRITICAL'} ({scope_label}) · {'Ochrana proti mrazu' if cs else 'Anti-Freeze'}"
                    )
                    crit_lines: list[str] = []
                    for _, display_name, t_str, is_win_open in frozen_entries:
                        line = (
                            f"{display_name}: {t_str} °C"
                            if t_str
                            else display_name
                        )
                        if is_win_open:
                            line += " (otevřené okno!)" if cs else " (window open!)"
                        crit_lines.append(line)
                    message = "\n".join(crit_lines)
                    recipients = targets if new_crit else missing_targets
                    for tgt in recipients:
                        already_sent.add(tgt["service"])
                        await self._async_send(
                            tgt["service"],
                            {
                                "title": title,
                                "message": message,
                                "data": _build_platform_data(
                                    platform=tgt["platform"],
                                    tag=crit_tag,
                                    category=NOTIF_CAT_CRITICAL,
                                    dashboard_url=dashboard_url,
                                ),
                            },
                        )
            else:
                self._critical_signatures.pop(crit_tag, None)

        # Clean up any previously sent tags whose condition ended or scope changed
        for stale_live in list(self._live_sent_services):
            if stale_live not in active_live_tags:
                await self._async_clear_tag(stale_live, self._live_sent_services)
        for stale_warn in list(self._warning_sent_services):
            if stale_warn not in active_warn_tags:
                await self._async_clear_tag(stale_warn, self._warning_sent_services)
        for stale_crit in list(self._critical_sent_services):
            if stale_crit not in active_crit_tags:
                await self._async_clear_tag(stale_crit, self._critical_sent_services)

    async def async_send_test(
        self,
        *,
        target_id: str,
        category: str,
        dashboard_url: str,
    ) -> list[str]:
        """Send an immediate test notification to all mobile apps resolved for target_id."""
        cs = _is_czech(self.hass)
        targets = resolve_target_services(self.hass, [target_id])
        sent_to: list[str] = []
        now_ts = int(dt_util.utcnow().timestamp())
        tag = f"zonetherm_test_{category}"

        if category == NOTIF_CAT_LIVE_HEATING:
            title = "ZoneTherm (Test) · Topí 2 místnosti" if cs else "ZoneTherm (Test) · Heating 2 rooms"
            message = (
                "Ložnice  20,0 → 21 °C (95 %)\nObývák  20,8 → 21 °C (40 %)"
                if cs
                else "Bedroom  20.0 → 21 °C (95 %)\nLiving room  20.8 → 21 °C (40 %)"
            )
            started_ts: int | None = now_ts
        elif category == NOTIF_CAT_CRITICAL:
            title = (
                "ZoneTherm (Test) · KRITICKÁ ochrana proti mrazu"
                if cs
                else "ZoneTherm (Test) · CRITICAL Anti-Freeze"
            )
            message = (
                "Ložnice: 5,8 °C (otevřené okno!)\nKuchyně: 6,4 °C"
                if cs
                else "Bedroom: 5.8 °C (window open!)\nKitchen: 6.4 °C"
            )
            started_ts = None
        else:
            title = "ZoneTherm (Test) · Varování (2)" if cs else "ZoneTherm (Test) · Warning (2)"
            message = (
                "Kuchyně: Nízká baterie hlavice (18 %)\nLožnice: Odpojený teploměr (> 15 min)"
                if cs
                else "Kitchen: Low TRV battery (18 %)\nBedroom: Temperature sensor disconnected (> 15 min)"
            )
            started_ts = None

        for tgt in targets:
            await self._async_send(
                tgt["service"],
                {
                    "title": title,
                    "message": message,
                    "data": _build_platform_data(
                        platform=tgt["platform"],
                        tag=tag,
                        category=category,
                        dashboard_url=dashboard_url,
                        started_ts=started_ts,
                    ),
                },
            )
            sent_to.append(tgt["service"])

        return sent_to
