// The home page's promo video, in English and in Egyptian Arabic: a poster with one play button and a
// language switch; the player's own controls appear once it plays. Phones get the 720p file.
(() => {
  const video = document.querySelector("[data-promo]");
  const play = document.querySelector("[data-promo-play]");
  const len = document.querySelector("[data-promo-len]");
  if (!video || !play) return;
  const CUTS = {
    en: { file: "afh-promo-en-v13", poster: "/assets/promo-poster-en-v13.webp", length: "3:46" },
    ar: { file: "afh-promo-ar-v13", poster: "/assets/promo-poster-ar-v13.webp", length: "3:21" },
  };
  const big = matchMedia("(min-width: 900px)");
  let lang = "en";
  const set = (next) => {
    lang = next;
    const cut = CUTS[lang];
    video.pause();
    video.controls = false;
    video.poster = cut.poster;
    video.src = `/downloads/video/${cut.file}${big.matches ? "" : "-720"}.mp4`;
    video.preload = "none";
    play.hidden = false;
    play.setAttribute("aria-label", `Play the video (${cut.length})`);
    if (len) len.textContent = cut.length;
    document.querySelectorAll("[data-promo-lang]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.promoLang === lang)));
  };
  document.querySelectorAll("[data-promo-lang]").forEach((b) => b.addEventListener("click", () => set(b.dataset.promoLang)));
  play.addEventListener("click", () => {
    video.controls = true;
    play.hidden = true;
    video.play().catch(() => { play.hidden = false; video.controls = false; });
  });
  video.addEventListener("ended", () => set(lang));
  set(lang);
})();
