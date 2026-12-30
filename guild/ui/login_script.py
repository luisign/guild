from __future__ import annotations
import json
from PySide6.QtCore import QFile, QIODevice

CHANNEL_RESOURCE = ":/qtwebchannel/qwebchannel.js"

OBJECT_NAME = "guildLogin"

SCRIPT_NAME = "guild-login"

PAGE_API = "window.__guildLogin"

BODY = r"""
(function () {
  if (window.__guildLogin) { return; }
  if (typeof qt === 'undefined' || !qt.webChannelTransport) { return; }

  var REPORT_DELAY = 250;
  var USERNAME_TYPES = ['text', 'email', 'tel'];
  var reported = new WeakSet();
  var endpoint = null;
  var timer = null;

  function visible(el) {
    if (!el.isConnected) { return false; }
    var style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || style.visibility === 'collapse') { return false; }
    if (parseFloat(style.opacity) === 0) { return false; }
    var box = el.getBoundingClientRect();
    if (box.width <= 0 || box.height <= 0) { return false; }
    if (box.right + window.scrollX <= 0 || box.bottom + window.scrollY <= 0) { return false; }
    return true;
  }

  function usable(el) {
    return !el.disabled && !el.readOnly;
  }

  function passwordFields() {
    var all = document.querySelectorAll('input[type="password" i]');
    var found = [];
    for (var i = 0; i < all.length; i++) {
      if (visible(all[i]) && usable(all[i])) { found.push(all[i]); }
    }
    return found;
  }

  function usernameFor(form, password) {
    var found = null;
    var fields = form.elements;
    for (var i = 0; i < fields.length; i++) {
      var field = fields[i];
      if (field === password) { break; }
      if (!(field instanceof HTMLInputElement)) { continue; }
      if (USERNAME_TYPES.indexOf(field.type) === -1) { continue; }
      if (field.autocomplete === 'one-time-code') { continue; }
      if (visible(field) && usable(field)) { found = field; }
    }
    return found;
  }

  function loginForms() {
    var passwords = passwordFields();
    var forms = [];
    var result = [];
    for (var i = 0; i < passwords.length; i++) {
      var form = passwords[i].form;
      if (!form || forms.indexOf(form) !== -1) { continue; }
      forms.push(form);
      var inside = passwords.filter(function (item) { return item.form === form; });
      if (inside.length !== 1) { continue; }
      result.push({ form: form, password: inside[0], username: usernameFor(form, inside[0]) });
    }
    return result;
  }

  function originOf(target) {
    try {
      var url = new URL(target === null ? '' : target, document.baseURI);
      if (url.protocol === 'javascript:') { return location.origin; }
      return url.origin;
    } catch (error) {
      return null;
    }
  }

  function sendsOnlyHere(form) {
    if (originOf(form.getAttribute('action')) !== location.origin) { return false; }
    var overrides = form.querySelectorAll('[formaction]');
    for (var i = 0; i < overrides.length; i++) {
      if (originOf(overrides[i].getAttribute('formaction')) !== location.origin) { return false; }
    }
    return true;
  }

  function usableEntries() {
    return loginForms().filter(function (entry) { return entry.username && sendsOnlyHere(entry.form); });
  }

  function report() {
    timer = null;
    if (!endpoint) { return; }
    var entries = usableEntries();
    var fresh = false;
    for (var i = 0; i < entries.length; i++) {
      if (!reported.has(entries[i].password)) {
        reported.add(entries[i].password);
        fresh = true;
      }
    }
    if (fresh) { endpoint.formSeen(); }
  }

  function schedule() {
    if (timer === null) { timer = setTimeout(report, REPORT_DELAY); }
  }

  function onSubmit(event) {
    if (!event.isTrusted || !endpoint) { return; }
    var form = event.target;
    if (!(form instanceof HTMLFormElement)) { return; }
    var entries = usableEntries();
    for (var i = 0; i < entries.length; i++) {
      if (entries[i].form !== form) { continue; }
      var username = entries[i].username.value.trim();
      var password = entries[i].password.value;
      if (username && password) { endpoint.loginSubmitted(location.origin, username, password); }
      return;
    }
  }

  function setValue(field, value) {
    var setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    setter.call(field, value);
    field.dispatchEvent(new Event('input', { bubbles: true }));
    field.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function fill(origin, username, password) {
    if (location.origin !== origin) { return 'origin'; }
    var entries = usableEntries();
    if (entries.length !== 1) { return 'form'; }
    var entry = entries[0];
    if (entry.password.value) { return 'filled'; }
    var current = entry.username.value.trim();
    if (current && current !== username) { return 'user'; }
    if (!current) { setValue(entry.username, username); }
    setValue(entry.password, password);
    return 'ok';
  }

  window.__guildLogin = {
    fill: fill,
    hasPassword: function () { return passwordFields().length > 0; }
  };

  window.addEventListener('submit', onSubmit, true);
  document.addEventListener('focusin', function (event) {
    if (event.target && event.target.tagName === 'INPUT') { schedule(); }
  }, true);
  new MutationObserver(schedule).observe(document.documentElement, { childList: true, subtree: true });
  new QWebChannel(qt.webChannelTransport, function (channel) {
    endpoint = channel.objects.guildLogin;
    schedule();
  });
})();
"""

def _channel_source() -> str:
    resource = QFile(CHANNEL_RESOURCE)
    if not resource.open(QIODevice.OpenModeFlag.ReadOnly):
        return ""
    try:
        return bytes(resource.readAll()).decode("utf-8")
    finally:
        resource.close()

def source() -> str:
    return _channel_source() + "\n" + BODY

def fill_call(origin: str, username: str, password: str) -> str:
    arguments = ", ".join(json.dumps(value) for value in (origin, username, password))
    return f"typeof {PAGE_API} === 'object' ? {PAGE_API}.fill({arguments}) : 'missing'"

PROBE_CALL = f"typeof {PAGE_API} === 'object' ? {PAGE_API}.hasPassword() : null"
