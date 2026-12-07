const youtubeOrigin = "https://www.youtube.com";
const canonicalUrl = /^https:\/\/www\.youtube\.com\/(?:watch\?v=[\w-]{11}|playlist\?list=[\w-]{2,150})$/;

chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (message?.type !== "download" || sender.id !== chrome.runtime.id ||
      sender.origin !== youtubeOrigin || sender.frameId !== 0 ||
      typeof message.url !== "string" || !canonicalUrl.test(message.url)) {
    return false;
  }
  chrome.runtime.sendNativeMessage("com.mediago.chrome", { url: message.url }, (reply) => {
    if (chrome.runtime.lastError) {
      respond({ error: "Could not reach MediaGo. Check the Windows connector setup." });
      return;
    }
    respond(reply ?? { error: "MediaGo did not reply." });
  });
  return true;
});
