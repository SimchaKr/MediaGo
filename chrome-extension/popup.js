const format = document.querySelector("#format");
const height = document.querySelector("#height");
const bitrate = document.querySelector("#bitrate");
const downloadPlaylist = document.querySelector("#download-playlist");
const playlistFolder = document.querySelector("#playlist-folder");
const mergePlaylist = document.querySelector("#merge-playlist");
const deleteParts = document.querySelector("#delete-parts");
const feedback = document.querySelector("#feedback");
const jobStatus = document.querySelector("#job");
const jobPanel = document.querySelector("#job-panel");
const jobControls = document.querySelector("#job-controls");
const pauseButton = document.querySelector("#pause-download");
const cancelButton = document.querySelector("#cancel-download");
const pauseIcon = document.querySelector("#pause-icon");
const resumeIcon = document.querySelector("#resume-icon");
const progress = document.querySelector("#job-progress");
const downloadButton = document.querySelector("#download");
const openLastFolder = document.querySelector("#open-last-folder");
const changeFolder = document.querySelector("#change-folder");
const resetFolder = document.querySelector("#reset-folder");
const folderName = document.querySelector("#folder-name");
const folderStatus = document.querySelector("#folder-status");
const form = document.querySelector("form");

let targets = {};
let playlistPreferred = false;
let loading = true;
let submitting = false;
let job;
let selectedFolder;
let picker;
let lastDownloadFolder;

function selectedTarget() {
  return (downloadPlaylist.checked ? targets.playlist : targets.video) ?? targets.playlist;
}

function updateOptions() {
  document.querySelector("#video-settings").hidden = format.value === "mp3";
  document.querySelector("#audio-settings").hidden = format.value !== "mp3";
  document.querySelector("#playlist-choice").hidden = !targets.playlist;
  document.querySelector("#playlist-options").hidden = !downloadPlaylist.checked || !targets.playlist;
  document.querySelector("#delete-option").hidden = !mergePlaylist.checked;
  const busy = loading || submitting || mediaGoJobActive(job) || picker?.active;
  downloadButton.disabled = Boolean(busy || !selectedTarget());
  openLastFolder.hidden = !lastDownloadFolder;
  changeFolder.disabled = Boolean(busy);
  resetFolder.disabled = Boolean(busy);
  resetFolder.hidden = !selectedFolder;
  folderName.textContent = selectedFolder ?? "Downloads";
  folderStatus.textContent = picker?.active ? "Choose a save folder in Windows…" : picker?.error ?? "";
  folderStatus.hidden = !folderStatus.textContent;

  const visibleJob = mediaGoJobActive(job) || (job?.url && job.url === selectedTarget()) ? job : null;
  jobStatus.textContent = mediaGoJobText(visibleJob);
  jobPanel.hidden = !jobStatus.textContent;
  jobControls.hidden = !mediaGoJobActive(visibleJob);
  const canResume = ["paused", "pausing"].includes(visibleJob?.state);
  pauseButton.disabled = visibleJob?.state !== "downloading" && !canResume;
  cancelButton.disabled = submitting || visibleJob?.state === "cancelling";
  pauseIcon.toggleAttribute("hidden", canResume);
  resumeIcon.toggleAttribute("hidden", !canResume);
  pauseButton.title = canResume ? "Resume download" : "Pause download";
  pauseButton.setAttribute("aria-label", pauseButton.title);
  mediaGoRenderProgress(progress, visibleJob);
}

function showJob(current) {
  job = current;
  updateOptions();
}

function readSettings() {
  return {
    format: format.value,
    height: height.value,
    bitrate: bitrate.value,
    downloadPlaylist: playlistPreferred,
    playlistFolder: playlistFolder.checked,
    mergePlaylist: mergePlaylist.checked,
    deleteParts: mergePlaylist.checked && deleteParts.checked
  };
}

form.inert = true;
Promise.all([
  chrome.storage.local.get(["settings", "downloadFolder", "lastDownloadFolder"]),
  chrome.runtime.sendMessage({ type: "context" })
]).then(([{ settings = {}, downloadFolder, lastDownloadFolder: previousFolder }, context]) => {
  selectedFolder = downloadFolder;
  lastDownloadFolder = previousFolder;
  targets = context?.targets ?? {};
  format.value = settings.format ?? "video";
  height.value = settings.height ?? "best";
  bitrate.value = settings.bitrate ?? "192";
  playlistPreferred = settings.downloadPlaylist ?? false;
  downloadPlaylist.checked = Boolean(targets.playlist && (!targets.video || playlistPreferred));
  downloadPlaylist.disabled = !targets.video;
  playlistFolder.checked = settings.playlistFolder ?? true;
  mergePlaylist.checked = settings.mergePlaylist ?? false;
  deleteParts.checked = mergePlaylist.checked && (settings.deleteParts ?? false);
  if (!targets.video && !targets.playlist) {
    feedback.textContent = "Open a track, video, or playlist on YouTube or YouTube Music.";
  }
}).catch(() => {
  feedback.textContent = "Could not load MediaGo. Close and reopen it.";
}).finally(() => {
  loading = false;
  form.inert = false;
  updateOptions();
});

chrome.storage.session.get(["job", "folderPicker"]).then(({ job, folderPicker }) => {
  picker = folderPicker;
  showJob(job);
}).catch(console.error);
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "session" && changes.job) showJob(changes.job.newValue);
  if (area === "session" && changes.folderPicker) {
    picker = changes.folderPicker.newValue;
    updateOptions();
  }
  if (area === "local" && changes.downloadFolder) {
    selectedFolder = changes.downloadFolder.newValue;
    updateOptions();
  }
  if (area === "local" && changes.lastDownloadFolder) {
    lastDownloadFolder = changes.lastDownloadFolder.newValue;
    updateOptions();
  }
});

form.addEventListener("change", async event => {
  if (event.target === downloadPlaylist) playlistPreferred = downloadPlaylist.checked;
  if (!mergePlaylist.checked) deleteParts.checked = false;
  updateOptions();
  try {
    await chrome.storage.local.set({ settings: readSettings() });
  } catch {
    feedback.textContent = "Could not save settings.";
  }
});

downloadButton.addEventListener("click", async () => {
  if (downloadButton.disabled) return;
  submitting = true;
  feedback.textContent = "";
  const url = selectedTarget();
  showJob({ state: "connecting", url });
  try {
    const reply = await chrome.runtime.sendMessage({
      type: "download",
      playlist: downloadPlaylist.checked,
      settings: readSettings()
    });
    if (!reply?.job) {
      showJob({ state: "error", url, message: reply?.error ?? "Could not start the download." });
    }
  } catch {
    showJob({ state: "error", url, message: "Could not start the download. Reopen MediaGo and try again." });
  } finally {
    submitting = false;
    updateOptions();
  }
});

changeFolder.addEventListener("click", async () => {
  if (changeFolder.disabled) return;
  picker = { active: true };
  updateOptions();
  try {
    const reply = await chrome.runtime.sendMessage({ type: "pick-folder" });
    if (!reply?.ok) throw new Error(reply?.error ?? "Could not open the folder picker.");
  } catch (error) {
    picker = { error: error.message };
    updateOptions();
  }
});

openLastFolder.addEventListener("click", async () => {
  openLastFolder.disabled = true;
  feedback.textContent = "";
  try {
    const reply = await chrome.runtime.sendMessage({ type: "open-last-download-folder" });
    if (!reply?.ok) feedback.textContent = reply?.error ?? "Could not open the last download folder.";
  } catch {
    feedback.textContent = "Could not open the last download folder.";
  } finally {
    openLastFolder.disabled = false;
  }
});

resetFolder.addEventListener("click", async () => {
  try {
    await chrome.storage.local.remove("downloadFolder");
    await chrome.storage.session.remove("folderPicker");
  } catch {
    picker = { error: "Could not restore Downloads." };
    updateOptions();
  }
});

async function sendControl(action) {
  try {
    const reply = await chrome.runtime.sendMessage({ type: "control", action, url: job?.url });
    if (!reply?.ok) throw new Error(reply?.error ?? "Could not control the download.");
  } catch (error) {
    feedback.textContent = error.message;
  }
}

pauseButton.addEventListener("click", () => {
  if (!pauseButton.disabled) {
    void sendControl(["paused", "pausing"].includes(job?.state) ? "resume" : "pause");
  }
});

cancelButton.addEventListener("click", () => {
  if (!cancelButton.disabled) void sendControl("cancel");
});
