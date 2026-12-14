const host = "com.mediago.chrome";
const version = 5;
const youtubeOrigins = new Set(["https://www.youtube.com", "https://music.youtube.com"]);
const activeStates = new Set(["connecting", "downloading", "merging", "pausing", "paused", "cancelling"]);
const terminalStates = new Set(["complete", "partial", "error", "cancelled"]);
let activeJob;
let controlJob;
let pickingFolder = false;

async function activeTargets() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!tab?.url) return {};
  const page = new URL(tab.url);
  if (!youtubeOrigins.has(page.origin)) return {};
  const path = page.pathname.replace(/\/$/, "");
  const videoId = path === "/watch" ? page.searchParams.get("v") :
    /^\/(?:shorts|live)\/([\w-]{11})$/.exec(path)?.[1];
  const playlistId = page.searchParams.get("list");
  const video = /^[\w-]{11}$/.test(videoId ?? "") ? page.origin + "/watch?v=" + videoId : null;
  const playlist = (video || path === "/playlist") && /^[\w-]{2,150}$/.test(playlistId ?? "") ?
    page.origin + "/playlist?list=" + playlistId : null;
  return { video, playlist };
}

function publish(job) {
  void chrome.storage.session.set({ job }).catch(console.error);
}

function connect(onReady, onUpdate, onFailure) {
  const port = chrome.runtime.connectNative(host);
  let ready = false;
  let closed = false;
  const finish = () => {
    closed = true;
    clearTimeout(timer);
    port.disconnect();
  };
  const fail = message => {
    finish();
    onFailure(message);
  };
  const timer = setTimeout(() => fail("The Windows connector did not respond."), 12000);
  port.onDisconnect.addListener(() => {
    const detail = chrome.runtime.lastError?.message;
    if (closed) return;
    clearTimeout(timer);
    onFailure(ready ? "The Windows connector stopped before finishing." :
      "Install or register the MediaGo Windows connector." + (detail ? " " + detail : ""));
  });
  port.onMessage.addListener(message => {
    if (!ready) {
      if (message?.type !== "ready" || message.version !== version) {
        fail("Chrome and the Windows connector are running different MediaGo builds. Run MediaGo Setup, then reload the extension.");
        return;
      }
      ready = true;
      clearTimeout(timer);
      onReady(port, finish);
      return;
    }
    onUpdate(message, finish);
  });
  port.postMessage({ type: "hello", version });
}

async function start(url, settings) {
  if (activeJob) return { error: "A MediaGo download is already running." };
  if (pickingFolder) return { error: "Finish choosing a save folder first." };
  let job = { url, state: "connecting" };
  let nativePort;
  activeJob = job;
  publish(job);
  const update = change => {
    job = { ...job, ...change };
    activeJob = activeStates.has(job.state) ? job : null;
    if (!activeJob) controlJob = null;
    publish(job);
  };
  const failed = message => update({ state: "error", message, percent: null });
  controlJob = (action, jobUrl) => {
    if (jobUrl !== job.url || job.state === "cancelling" ||
        (action === "pause" && job.state !== "downloading") ||
        (action === "resume" && !["pausing", "paused"].includes(job.state))) {
      return { error: "That action is unavailable for the current download." };
    }
    try {
      nativePort?.postMessage({ type: action });
    } catch {
      return { error: "The Windows connector did not receive the request." };
    }
    update({ state: { pause: "pausing", resume: "downloading", cancel: "cancelling" }[action] });
    return { ok: true };
  };
  const cancelledBeforeStart = () => update({ state: "cancelled", percent: null });
  try {
    const { downloadFolder = null } = await chrome.storage.local.get("downloadFolder");
    if (job.state === "cancelling") {
      cancelledBeforeStart();
      return { job };
    }
    connect(
      (port, finish) => {
        if (job.state === "cancelling") {
          finish();
          cancelledBeforeStart();
          return;
        }
        nativePort = port;
        port.postMessage({ type: "download", url, settings, folder: downloadFolder });
      },
      (message, finish) => {
        const state = message?.state;
        if (state === "paused") {
          if (job.state === "pausing") update({ state });
          return;
        }
        if (!["downloading", "merging"].includes(state) && !terminalStates.has(state)) return;
        if (terminalStates.has(state)) {
          if (typeof message.folderPath === "string" && message.folderPath) {
            void chrome.storage.local.set({ lastDownloadFolder: message.folderPath }).catch(console.error);
          }
          finish();
        }
        else if (job.state === "cancelling" ||
                 (state === "downloading" && ["pausing", "paused"].includes(job.state))) return;
        update({
          state,
          percent: message.resumed ? job.percent : message.percent ?? null,
          completed: message.completed ?? job.completed,
          total: message.total ?? job.total,
          folder: message.folder,
          merged: message.merged,
          deletedParts: message.deletedParts,
          message: message.message
        });
      },
      message => !nativePort && job.state === "cancelling" ?
        cancelledBeforeStart() : failed(message)
    );
  } catch {
    failed("Could not start the MediaGo Windows connector.");
  }
  return { job };
}

async function pickFolder() {
  if (activeJob || pickingFolder) return { error: "Wait for the current MediaGo operation to finish." };
  pickingFolder = true;
  const report = (active, error = "") =>
    chrome.storage.session.set({ folderPicker: { active, error } }).catch(console.error);
  const complete = error => {
    pickingFolder = false;
    void report(false, error);
  };
  try {
    await report(true);
    const { downloadFolder = null } = await chrome.storage.local.get("downloadFolder");
    connect(
      port => port.postMessage({ type: "pick-folder", folder: downloadFolder }),
      (message, finish) => {
        if (message?.state === "folder-picked" && typeof message.folder === "string") {
          chrome.storage.local.set({ downloadFolder: message.folder }).then(
            () => complete(),
            () => complete("Could not save the new download location.")
          ).finally(finish);
        } else {
          finish();
          complete(message?.state === "cancelled" ? "" :
            message?.message ?? "Could not open the folder picker.");
        }
      },
      complete
    );
    return { ok: true };
  } catch {
    complete("Could not open the folder picker.");
    return { error: "Could not open the folder picker." };
  }
}

async function openLastDownloadFolder() {
  const { lastDownloadFolder } = await chrome.storage.local.get("lastDownloadFolder");
  if (!lastDownloadFolder) return { error: "Download a file first." };
  return new Promise(resolve => {
    connect(
      port => port.postMessage({ type: "open-folder", folder: lastDownloadFolder }),
      (message, finish) => {
        finish();
        resolve(message?.state === "folder-opened" ? { ok: true } :
          { error: message?.message ?? "Could not open the last download folder." });
      },
      error => resolve({ error })
    );
  });
}

chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (sender.id !== chrome.runtime.id || sender.url !== chrome.runtime.getURL("popup.html")) {
    return false;
  }
  if (message?.type === "context") {
    activeTargets().then(targets => respond({ targets })).catch(() => respond({ targets: {} }));
    return true;
  }
  if (message?.type === "pick-folder") {
    void pickFolder().then(respond);
    return true;
  }
  if (message?.type === "open-last-download-folder") {
    openLastDownloadFolder().then(respond).catch(() =>
      respond({ error: "Could not open the last download folder." }));
    return true;
  }
  if (message?.type === "control" && ["pause", "resume", "cancel"].includes(message.action)) {
    respond(controlJob?.(message.action, message.url) ?? { error: "No MediaGo download is running." });
    return false;
  }
  if (message?.type === "download" && message.settings &&
      typeof message.settings === "object" && !Array.isArray(message.settings)) {
    activeTargets().then(async ({ video, playlist }) => {
      if (message.playlist && !playlist) {
        respond({ error: "The active tab no longer has a playlist. Reopen MediaGo." });
        return;
      }
      const url = (message.playlist ? playlist : video) ?? playlist;
      respond(url ? await start(url, message.settings) :
        { error: "Open a YouTube or YouTube Music video or playlist to download." });
    }).catch(() => respond({ error: "Could not read the active YouTube tab." }));
    return true;
  }
  return false;
});
