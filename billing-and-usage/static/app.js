// Pages are chosen by the part of the address after "#", so every address stays relative.
function markCurrentPage() {
  const current = location.hash || "#/";
  for (const link of document.querySelectorAll("nav a")) {
    if (link.getAttribute("href") === current) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  }
}

window.addEventListener("hashchange", markCurrentPage);
markCurrentPage();
