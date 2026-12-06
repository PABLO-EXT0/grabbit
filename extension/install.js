// Firefox offers to install an add-on only when the user clicks a link to its .xpi in a page.
import { releaseUrl, safeUrl } from "./update.js";

const version = new URLSearchParams(location.search).get("v");
const link = document.querySelector("#install");
const url = /^\d+(\.\d+)*$/.test(version ?? "") ? releaseUrl(version) : "";
if (safeUrl(url)) {
  document.querySelector("#text").textContent = `Grabbit ${version} is ready. Firefox asks before it installs it.`;
  link.href = url;
  link.textContent = `Install Grabbit ${version}`;
  link.hidden = false;
  link.focus();
} else {
  document.querySelector("#text").textContent = "This link is not a Grabbit release.";
}
