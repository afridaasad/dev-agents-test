/* The page a vendor's invite link opens. */
import { api } from "./api.js";
import { onSubmit, showErrors } from "./forms.js";

const byId = (id) => document.getElementById(id);
export const INVITE = "invite/"; // in the address after "#/", followed by the token
const token = () => location.hash.replace("#/" + INVITE, "");
let latest = 0; // only the newest check may fill the page

export function clearInvite() {
  latest += 1;
  byId("invite-form").hidden = true;
  byId("invite-form").reset();
  showErrors(byId("invite-form"), "");
  byId("invite-who").textContent = "";
  byId("invite-loading").hidden = true;
  byId("invite-error").hidden = true;
}

export async function loadInvite() {
  const load = ++latest;
  byId("invite-error").hidden = true;
  byId("invite-loading").hidden = false;
  try {
    const invite = await api("invite/check", { token: token() });
    if (load !== latest) return;
    byId("invite-who").textContent = "Hello " + invite.contact_name + ". " + invite.company + " has invited "
      + invite.company_name + ". You will sign in with " + invite.email + ".";
    byId("invite-form").hidden = false;
  } catch (error) {
    if (load !== latest) return;
    byId("invite-error-text").textContent = error.message;
    byId("invite-retry").hidden = error.status === 400; // trying a dead link again cannot help
    byId("invite-error").hidden = false;
  }
  byId("invite-loading").hidden = true;
}

/* done is called once the password is saved. */
export function setUpInvite(done) {
  onSubmit(byId("invite-form"), async (details) => {
    await api("invite/accept", { ...details, token: token() });
    done();
  });
  byId("invite-retry").addEventListener("click", loadInvite);
}
