(() => {
  const panel = document.createElement("div");
  panel.style.cssText = "position:fixed;bottom:24px;left:24px;z-index:2147483647";
  const shadow = panel.attachShadow({ mode: "closed" });
  const button = document.createElement("button");
  button.type = "button";
  button.style.cssText = "background:#08245d;color:white;border:1px solid #31d6da;" +
    "border-radius:8px;padding:10px 14px;font:600 14px system-ui;cursor:pointer";
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  status.style.cssText = "background:#08245d;color:white;max-width:240px;" +
    "border-radius:6px;margin-top:4px;font:14px system-ui";
  shadow.append(button, status);

  function currentTarget() {
    const page = new URL(location.href);
    const video = page.pathname === "/watch" ? page.searchParams.get("v") :
      /^\/(?:shorts|live)\/([\w-]{11})\/?$/.exec(page.pathname)?.[1];
    if (video && /^[\w-]{11}$/.test(video)) {
      return { url: page.origin + "/watch?v=" + video, label: "Download with MediaGo" };
    }
    const playlist = page.searchParams.get("list");
    if (page.pathname === "/playlist" && playlist && /^[\w-]{2,150}$/.test(playlist)) {
      return { url: page.origin + "/playlist?list=" + playlist, label: "Download playlist with MediaGo" };
    }
    return null;
  }

  function updateButton() {
    const target = currentTarget();
    panel.hidden = !target;
    button.textContent = target?.label ?? "";
    status.textContent = "";
  }

  button.addEventListener("click", async (event) => {
    if (!event.isTrusted || button.disabled) return;
    const target = currentTarget();
    if (!target) return;
    button.disabled = true;
    status.textContent = "Opening MediaGo…";
    let result;
    try {
      result = await chrome.runtime.sendMessage({ type: "download", url: target.url });
    } catch {
      result = { error: "Reload this YouTube tab and try again." };
    } finally {
      button.disabled = false;
    }
    if (currentTarget()?.url === target.url) {
      status.textContent = result?.ok ? "Opened MediaGo" : result?.error ?? "MediaGo did not reply.";
    }
  });

  document.body.append(panel);
  updateButton();
  document.addEventListener("yt-navigate-finish", updateButton);
  window.addEventListener("popstate", updateButton);
})();
