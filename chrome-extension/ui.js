function mediaGoJobActive(job) {
  return ["connecting", "downloading", "merging", "pausing", "paused", "cancelling"].includes(job?.state);
}

function mediaGoRenderProgress(progress, job) {
  progress.hidden = !["downloading", "merging", "pausing", "paused", "cancelling"].includes(job?.state);
  if (Number.isFinite(job?.percent)) progress.value = job.percent;
  else progress.removeAttribute("value");
}

function mediaGoJobText(job) {
  if (!job) return "";
  const count = job.completed ?? 0;
  const files = count === 1 ? "1 file" : count + " files";
  switch (job.state) {
    case "connecting":
      return "Starting download…";
    case "downloading": {
      const progress = Number.isFinite(job.percent) ? " · " + job.percent + "%" : "";
      const items = job.total ? count + " of " + job.total + " items saved" : (count ? files + " saved" : "");
      return "Downloading" + progress + (items ? " · " + items : "…");
    }
    case "merging":
      return "Merging playlist" + (Number.isFinite(job.percent) ? " · " + job.percent + "%" : "…");
    case "pausing":
      return "Pausing…";
    case "paused":
      return Number.isFinite(job.percent) ? "Paused · " + job.percent + "%" : "Paused";
    case "cancelling":
      return "Cancelling…";
    case "cancelled":
      return job.message || "Download cancelled.";
    case "complete":
      if (job.message) return job.message;
      if (job.merged) return (job.deletedParts ? "Saved merged file" : "Saved merged file and " + files) +
        (job.folder ? " in " + job.folder : "") + ".";
      return "Saved " + files + (job.folder ? " in " + job.folder : "") + ".";
    case "partial":
      return job.message || "Saved " + files + " · some items could not be downloaded.";
    case "error":
      return job.message || "Download failed.";
    default:
      return "";
  }
}
