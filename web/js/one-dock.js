// AFH One (1.75): the box you write in holds only writing. How the agent works (its mode, what it may do without
// asking, its model) sits in a floating pill under the box, and the vault's key is a round beside it: the same shape as
// the dock under Rafiq's box. Other interfaces keep everything inside the box, so the parts are only moved while AFH One
// is on, and put back exactly where they were when it is not.
const MOVED = ["pick-agent", "pick-mode", "draft-goal", "draft-memory", "draft-worktree", "jobs-pill", "pick-model", "tps", "usage-meter", "ctx-meter"];
let homes = null;

function sync() {
  const on = document.documentElement.dataset.skin === "one";
  const form = document.getElementById("composer");
  if (!form) return;
  let dock = document.getElementById("one-dock");
  if (on && !dock) {
    dock = document.createElement("div");
    dock.id = "one-dock";
    dock.className = "one-dock";
    const pill = document.createElement("div");
    pill.className = "one-pill";
    dock.append(pill);
    homes = [];
    const take = (id, to) => {
      const n = document.getElementById(id);
      if (!n) return;
      homes.push([n, n.parentNode, n.nextSibling]);
      to.append(n);
    };
    for (const id of MOVED) take(id, pill);
    take("btn-vault", dock);
    form.after(dock);
  } else if (!on && dock) {
    // back to front, so each one's remembered neighbour is already home
    for (const [n, parent, next] of (homes || []).reverse()) parent.insertBefore(n, next && next.parentNode === parent ? next : null);
    homes = null;
    dock.remove();
  }
}

addEventListener("afh-interface", sync);
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", sync);
else sync();
export const syncOneDock = sync;
