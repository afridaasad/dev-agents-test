/* The Vendors page: adding a vendor. */
import { api } from "./api.js";
import { onSubmit } from "./forms.js";

/* app is what main.js lets this page do: refreshUser, signedOut, notify. */
export function setUpVendors(app) {
  const form = document.getElementById("vendor-form");
  onSubmit(form, async (details) => {
    app.notify("");
    try {
      const { vendor } = await api("vendors", details);
      form.reset();
      app.notify(vendor.company_name + " has been added.");
      document.querySelector("#view-vendors h1").focus(); // brings the confirmation into view
    } catch (error) {
      // A sign-in that ended or a role that changed is handled by leaving the page.
      if (error.status === 401) app.signedOut("Please sign in to continue.");
      else if (error.status === 403) await app.refreshUser();
      else throw error;
    }
  });
}
