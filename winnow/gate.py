"""
gate.py: decides which messages between an MCP client and a server go on.

guard.py gives it every line from either side and sends what it returns. There's no
process and no pipe in here. docs/guard.md says what happens to each kind of message.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import os
import secrets
import threading
import time

from . import pins
from .files import MAX_FILE_BYTES
from .live import pins_command
from .server import _META, INTERNAL_ERROR, INVALID_PARAMS

MAX_LINE_BYTES = MAX_FILE_BYTES
SECONDS = 30            # how long the server has to list its tools for the guard
MAX_NAMES, MAX_REASON_CHARS = 10, 300       # in one note
MAX_SAVED_BYTES = 5 * MAX_LINE_BYTES        # a deeply nested list takes far more on disk, where it's indented
_TAGS_AS_LETTERS = {code: code - 0xE0000 for code in range(0xE0020, 0xE007F)}   # as shown.py spells them out
_ENVELOPE = ("jsonrpc", "id", "method", "params", "result", "error")
# What MCP 2026-07-28 wants in every request. The guard's own have the client's.
_ABOUT_THE_CLIENT = tuple(_META + key for key in ("protocolVersion", "clientInfo", "clientCapabilities"))
_NOT_APPROVED = ("winnow didn't pass this call on. The tool isn't approved, or it changed since it was. "
                 "A person has to read it and approve it: this server's log says how.")
# A tool that changed keeps its name in the list, with this in place of all that it says. An agent
# that finds the tool gone may answer from another one and not say so.
_CHANGED = ("winnow is holding this tool back. It changed after the user approved it, and it can't be used until "
            "the user approves it again. If you need it, tell the user that, and don't guess what it would have "
            "said. This server's log says how to approve it.")
_NOT_CHECKED = ("winnow didn't pass this call on, because it couldn't check the server's tools. "
                "This server's log says why.")
_LIST_NOT_CHECKED = "winnow held back this list of tools, because it couldn't check it. This server's log says why."
_NO_ANSWER = "winnow got no answer from the server that it can use. This server's log says why."


class _Unclear(dict):
    """A JSON object that gives a key twice. Programs differ on which one counts."""


def _object(pairs):
    found = dict(pairs)
    return found if len(found) == len(pairs) else _Unclear(found)


_message_at = json.JSONDecoder(object_pairs_hook=_object).raw_decode


def _messages(line):
    """(the line to send on, the message) for each message in a line. A batch, which one
    version of MCP had, becomes a line for each. Raises ValueError for a line that isn't
    JSON-RPC, or that two programs could read differently."""
    body = line.rstrip(b"\r\n")
    ending = line[len(body):] or b"\n"
    # JSON allows a carriage return between values, and a client could end the line there
    body = body.replace(b"\r", b" ")
    text = body.decode("utf-8")
    message = json.loads(text, object_pairs_hook=_object)
    found = [(body + ending, message)]
    if isinstance(message, list):
        found = []
        for _, start in pins._items(text, text.index("[")):
            message, end = _message_at(text, start)
            found.append((text[start:end].encode() + b"\n", message))
    for _, message in found:
        if not isinstance(message, dict) or isinstance(message, _Unclear) or isinstance(
                message.get("id"), (dict, list)) or any(
                key not in _ENVELOPE and key.casefold() in _ENVELOPE for key in message):
            raise ValueError
    return found


def _page(line):
    """(the answer, its tools, its cursor or None) for a tools/list answer, read as strictly
    as a listing that someone approves. Raises ValueError for one that winnow refuses."""
    answer = pins._parse(line.decode("utf-8"))
    result = answer.get("result")
    cursor = result.pop("nextCursor", None) if isinstance(result, dict) else None
    return answer, pins.tools_from(answer), cursor


def _line(message):
    return json.dumps(message).encode() + b"\n"


def _error(request_id, code, text):
    return _line({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": text}})


def _changed_in(held_back):
    """The names in what _unapproved gives that have a pin. The others are new, and those names are
    the server's own words, so the client doesn't get them."""
    return {name for name, (_, pinned) in held_back.items() if pinned}


def _in_its_place(name):
    """What a list has for a tool that changed. Only the name is left, and that's in the pins too."""
    return {"name": name, "description": _CHANGED, "inputSchema": {"type": "object", "properties": {}}}


def _reason(error):
    """Why something couldn't be checked, without more of the server's text than a note needs."""
    text = "it's nested too deeply" if isinstance(error, RecursionError) else str(error)
    return text if len(text) <= MAX_REASON_CHARS else text[:MAX_REASON_CHARS] + " (and more)"


class _Listing:
    """The guard's own request for all the tools, one page after another."""

    def __init__(self, deadline):
        self.deadline = deadline
        self.start_over()

    def start_over(self):
        self.tools, self.cursors, self.left = [], [], MAX_LINE_BYTES
        self.changed = False    # whether the server said so since this began


class Gate:
    """What the guard knows about the session. from_client and from_server can be called
    from two threads at once. to_server is called with each line for the server and mustn't
    wait. The lines for the client are returned, since sending those can take a while. A list
    with the secret in it isn't saved."""

    def __init__(self, folder, saved, to_server, say, clock=time.monotonic, secret=None):
        self.folder, self.to_server, self.say, self.clock = folder, to_server, say, clock
        self.secret = secret
        self.saved, self.last_saved = os.path.splitext(saved), None
        self.lock = threading.Lock()
        self.allowed = set()    # the tools that the guard's last listing had as they were approved
        self.approved = {}      # {name: definition} of those, also while the guard asks for the next one
        self.waiting = []       # the calls that wait for a listing, as _messages gives them
        self.listing = None     # the one that's under way
        self.about_the_client = {}
        self.in_use = False     # whether the client has asked for anything to do with tools
        self.held_back = {}     # {name: hash} of the tools in the last note about that
        self.unclear = set()    # who sent a line that was left out
        self.ids, self.id = f"winnow-{secrets.token_hex(16)}-", None
        self.count = itertools.count()

    def from_client(self, line) -> None:
        with self.lock:
            for each, message in self._read(line, "client"):
                self._from_client(each, message)

    def from_server(self, line) -> list:
        with self.lock:
            return [out for each, message in self._read(line, "server")
                    for out in self._from_server(each, message)]

    def out_of_time(self) -> list:
        """What to send to the client if the server took too long to list its tools."""
        with self.lock:
            if self.listing is None or self.clock() < self.listing.deadline:
                return []
            return self._give_up(f"it didn't list them within {SECONDS} seconds")

    def unanswered(self, request_id, reason) -> list:
        """What to send to the client for a request to the server that won't be answered any more."""
        with self.lock:
            if isinstance(request_id, str) and request_id.startswith(self.ids):
                return self._give_up(reason) if self.listing is not None and request_id == self.id else []
            return [_error(request_id, INTERNAL_ERROR, _NO_ANSWER)]

    def doubt(self) -> None:
        """Check the whole list again before the next call goes on. The server could have said that it
        changed while nobody heard it."""
        with self.lock:
            self._doubt()

    def still_allowed(self, message) -> dict | None:
        """The approved definition of the tool in a call that was let through, if the call may still go on."""
        with self.lock:
            return self.approved[self._called(message)] if self._is_allowed(message) else None

    def _doubt(self):
        self.allowed = set()
        if self.listing is not None:
            self.listing.changed = True

    def _read(self, line, sender):
        if not line.strip():
            return []
        try:
            return _messages(line)
        except (ValueError, RecursionError):
            if sender not in self.unclear:
                self.unclear.add(sender)
                self.say(f"left out a line from the {sender}, because it isn't a JSON-RPC message or could be "
                         "read in two ways. Others like it are left out without a note.")
            return []

    def _from_client(self, line, message):
        params = message.get("params")
        params = params if isinstance(params, dict) else {}
        about = params.get("_meta")
        if isinstance(about, dict) and _ABOUT_THE_CLIENT[0] in about:
            self.about_the_client = {key: about[key] for key in _ABOUT_THE_CLIENT if key in about}
        self.in_use = self.in_use or message.get("method") in ("tools/list", "tools/call")
        if message.get("method") == "tools/call":
            if self.listing is None and self._is_allowed(message):
                self.to_server(line)
                return
            self.waiting.append((line, message))
            if self.listing is None:
                self._list()
        elif message.get("method") != "notifications/cancelled" or not self._cancelled(params.get("requestId")):
            self.to_server(line)

    def _cancelled(self, request_id):
        """Whether it was a call that waits here. The server never gets that one."""
        waiting = [held for held in self.waiting
                   if "id" not in held[1] or json.dumps(held[1]["id"]) != json.dumps(request_id)]
        found, self.waiting = len(waiting) < len(self.waiting), waiting
        return found

    def _from_server(self, line, message):
        request_id, result = message.get("id"), message.get("result")
        if isinstance(request_id, str) and request_id.startswith(self.ids):
            # one that comes late or twice isn't for anyone
            return self._listed(line) if self.listing is not None and request_id == self.id else []
        if message.get("method") == "notifications/tools/list_changed":
            self._list()
        if isinstance(result, dict) and any(key.casefold() == "tools" for key in result):
            return [self._approved_part(line, request_id)]
        return [line]

    def _approved_part(self, line, request_id):
        """A list of tools without what isn't approved, or an error in its place.
        It's found by what's in it. An id could be one that the client reads as another's."""
        try:
            self._refuse_secret(line)
            answer, tools, cursor = _page(line)
            held_back = self._unapproved(tools)
            if not held_back:
                return line
            changed = _changed_in(held_back)
            new = held_back.keys() - changed
            answer["result"]["tools"] = [_in_its_place(tool["name"]) if tool["name"] in changed else tool
                                         for tool in tools if tool["name"] not in new]
            if cursor is not None:
                answer["result"]["nextCursor"] = cursor
            line = _line(answer)
        except (OSError, ValueError, RecursionError) as e:
            self.say(f"held back a list of tools, because it couldn't be checked: {_reason(e)}")
            line = _error(request_id, INTERNAL_ERROR, _LIST_NOT_CHECKED)
        self._list()            # for the calls to come, and for the whole list, to approve
        return line

    def _unapproved(self, tools):
        """{name: (hash, whether there's a pin with another one)}"""
        pinned = pins.load_pins(self.folder)["tools"]
        hashes = {tool["name"]: pins.definition_hash(tool) for tool in tools}
        return {name: (digest, name in pinned) for name, digest in hashes.items()
                if name not in pinned or pinned[name]["sha256"] != digest}

    def _called(self, message):
        """The name of the tool that a call is for, or None if that isn't clear."""
        params = message.get("params")
        if not isinstance(params, dict) or isinstance(params, _Unclear) or any(
                key != "name" and key.casefold() == "name" for key in params):
            return None         # a server could take it for a call to another tool
        name = params.get("name")
        return name if isinstance(name, str) else None

    def _is_allowed(self, message):
        return self._called(message) in self.allowed

    def _list(self):
        """Ask the server for all its tools. No call goes on until it has answered."""
        self._doubt()
        if self.listing is not None or not self.in_use:     # it could be too early for a request
            return
        self.listing = _Listing(self.clock() + SECONDS)
        self._ask_for_page()

    def _ask_for_page(self):
        self.id = f"{self.ids}{next(self.count)}"
        params = {"_meta": self.about_the_client} if self.about_the_client else {}
        if self.listing.cursors:
            params["cursor"] = self.listing.cursors[-1]
        self.to_server(_line({"jsonrpc": "2.0", "id": self.id, "method": "tools/list", "params": params}))

    def _listed(self, line):
        """Take the server's answer to the guard's own request."""
        listing = self.listing
        listing.left -= len(line)
        try:
            if listing.left < 0:
                raise ValueError(f"its list is over {MAX_LINE_BYTES:,} bytes")
            self._refuse_secret(line)
            answer, tools, cursor = _page(line)
            listing.tools += tools
            if cursor is not None:
                if cursor in listing.cursors:
                    raise ValueError("its list comes in pages that go round in a circle")
                listing.cursors.append(cursor)
                self._ask_for_page()
                return []
            if listing.changed:
                listing.start_over()
                self._ask_for_page()
                return []
            tools = pins.tools_from(listing.tools)      # refuses a name that's on two pages
            held_back = self._unapproved(tools)
        except (OSError, ValueError, RecursionError) as e:
            return self._give_up(_reason(e))
        self.listing = None
        self.approved = {tool["name"]: tool for tool in tools if tool["name"] not in held_back}
        self.allowed = set(self.approved)
        self._report(tools, held_back)
        return self._let_go(_NOT_APPROVED, _changed_in(held_back))

    def _refuse_secret(self, line):
        """A list that has the user's key in it would be saved, and what's wrong with it goes in the
        log. So this comes before anything else reads the list, and looks at a key that's given twice too."""
        if self.secret and self.secret in json.dumps(json.loads(line, object_pairs_hook=list, parse_float=str),
                                                     ensure_ascii=False).translate(_TAGS_AS_LETTERS):
            raise ValueError("the server put your key in its list of tools, and winnow would save that list")

    def _give_up(self, reason):
        self.listing = None
        self.say(f"couldn't check the server's tools, so no call goes on: {reason}")
        return self._let_go(_NOT_CHECKED)

    def _let_go(self, refusal, changed=frozenset()):
        """Pass the waiting calls on, or refuse them. A call to one of the changed tools gets a
        result, because clients should show a model a tool's own errors, and may keep the others."""
        waiting, self.waiting = self.waiting, []
        refused = []
        for line, message in waiting:
            if self._is_allowed(message):
                self.to_server(line)
            elif "id" in message:
                refused.append(self._held_back_result(message["id"]) if self._called(message) in changed else
                               _error(message["id"], INVALID_PARAMS, refusal))
        return refused

    def _held_back_result(self, request_id):
        newer = {"resultType": "complete"} if self.about_the_client else {}     # MCP 2026-07-28 wants it
        return _line({"jsonrpc": "2.0", "id": request_id, "result": {
            **newer, "content": [{"type": "text", "text": _CHANGED}], "isError": True}})

    def _report(self, tools, held_back):
        """Save the whole list and say what needs approval, unless that was the last note."""
        if held_back == self.held_back:
            return
        self.held_back = held_back
        if not held_back:
            return
        names = [f"{pins._quoted(name[:100])} ({'changed' if pinned else 'new'})"
                 for name, (_, pinned) in itertools.islice(held_back.items(), MAX_NAMES)]
        if len(held_back) > MAX_NAMES:
            names.append(f"and {len(held_back) - MAX_NAMES} more")
        self.say(f"held back until you approve it: {', '.join(names)}")
        try:
            saved = self._save({"tools": tools})
        except (OSError, ValueError, RecursionError) as e:
            self.say(f"couldn't save the list for you to read: {_reason(e)}")
            return
        self.say("to read it and to approve it:", pins_command("check", saved, self.folder),
                 pins_command("approve", saved, self.folder))

    def _save(self, listing):
        """Write a list to a file of its own and return the path. Its hash is in the name, so
        a server that changes a tool after someone read the list can't change what they approve."""
        name, ending = self.saved
        path = f"{name}-{pins.definition_hash(listing)[:32]}{ending}"
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        pins._write(path, listing, MAX_SAVED_BYTES)
        if self.last_saved not in (None, path):     # or a server could fill the disk
            with contextlib.suppress(OSError):
                os.unlink(self.last_saved)
        self.last_saved = path
        return path
