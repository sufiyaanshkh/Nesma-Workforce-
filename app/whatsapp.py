"""WhatsApp Cloud API integration for NESMA Workforce.

The module is credential-optional: the webhook routes work in local/mock mode when
META_WHATSAPP_TOKEN is not configured. Once configured, outbound messages are sent
through the Meta WhatsApp Cloud API.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import httpx

GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v23.0")
TOKEN = os.getenv("META_WHATSAPP_TOKEN", "").strip()
PHONE_NUMBER_ID = os.getenv("META_WHATSAPP_PHONE_NUMBER_ID", "").strip()
VERIFY_TOKEN = os.getenv("META_WHATSAPP_VERIFY_TOKEN", "nesma-verify-change-me").strip()
OWNER_PHONE = os.getenv("NESMA_OWNER_PHONE", "").replace("+", "").replace(" ", "").strip()
GRAPH_URL = f"https://graph.facebook.com/{GRAPH_VERSION}/{PHONE_NUMBER_ID}/messages"


def configured() -> bool:
    return bool(TOKEN and PHONE_NUMBER_ID)


def normalize_phone(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


async def send_text(to: str, body: str) -> dict[str, Any]:
    payload = {
        "messaging_product": "whatsapp",
        "to": normalize_phone(to),
        "type": "text",
        "text": {"preview_url": False, "body": body[:4096]},
    }
    if not configured():
        return {"ok": True, "mode": "mock", "payload": payload}
    headers = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(GRAPH_URL, headers=headers, json=payload)
        response.raise_for_status()
        return {"ok": True, "mode": "meta", "response": response.json()}


async def send_buttons(to: str, body: str, buttons: list[tuple[str, str]]) -> dict[str, Any]:
    actions = [{"type": "reply", "reply": {"id": bid, "title": title[:20]}} for bid, title in buttons[:3]]
    payload = {
        "messaging_product": "whatsapp",
        "to": normalize_phone(to),
        "type": "interactive",
        "interactive": {"type": "button", "body": {"text": body[:1024]}, "action": {"buttons": actions}},
    }
    if not configured():
        return {"ok": True, "mode": "mock", "payload": payload}
    headers = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(GRAPH_URL, headers=headers, json=payload)
        response.raise_for_status()
        return {"ok": True, "mode": "meta", "response": response.json()}


def extract_messages(payload: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for msg in value.get("messages", []) or []:
                item = {"from": msg.get("from", ""), "id": msg.get("id", ""), "type": msg.get("type", "")}
                if msg.get("type") == "text":
                    item["text"] = msg.get("text", {}).get("body", "")
                elif msg.get("type") == "interactive":
                    interactive = msg.get("interactive", {})
                    if interactive.get("type") == "button_reply":
                        item["text"] = interactive.get("button_reply", {}).get("id", "")
                    elif interactive.get("type") == "list_reply":
                        item["text"] = interactive.get("list_reply", {}).get("id", "")
                elif msg.get("type") == "location":
                    loc = msg.get("location", {})
                    item["location"] = {"lat": loc.get("latitude"), "lon": loc.get("longitude"), "name": loc.get("name", "")}
                out.append(item)
    return out


def menu_text() -> str:
    return (
        "👋 *NESMA Workforce*\n\n"
        "Choose an action:\n\n"
        "🟢 Clock In\n🔴 Clock Out\n☕ Break\n"
        "🎪 Projects\n⏱️ My Hours\n📊 Attendance\n🏖️ Leave\n\n"
        "You can also send: `status`, `today`, `help`."
    )
