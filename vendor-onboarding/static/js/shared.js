/* What more than one page needs. */

export function element(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}

/* A sign-in that ended or a role that changed is handled by leaving the page.
   app is what main.js lets the page do. True when there is nothing left to show. */
export async function handled(app, error) {
  if (error.status === 401) app.signedOut("Please sign in to continue.");
  else if (error.status === 403) await app.refreshUser();
  else return false;
  return true;
}
