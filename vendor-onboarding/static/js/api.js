/* Calls to the app. Addresses are relative because the app is published under a path prefix. */

export async function api(path, body) {
  const options = { headers: { "X-Requested-With": "vendor-onboarding" } };
  if (body instanceof FormData) {
    options.method = "POST";
    options.body = body; // the browser says what kind of content it is
  } else if (body !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await request(path, options);
  const data = await bodyOf(response, "json");
  if (!response.ok) throw failure(response.status, data);
  return data;
}

/* A file to save. A refusal is reported the same way as for any other call. */
export async function download(path) {
  const response = await request(path);
  if (!response.ok) throw failure(response.status, await bodyOf(response, "json"));
  return bodyOf(response, "blob");
}

async function request(path, options) {
  try {
    return await fetch("api/" + path, options);
  } catch (cause) {
    throw failure(0, { error: "Could not reach the app. Check your connection and try again." }, cause);
  }
}

async function bodyOf(response, kind) {
  try {
    return await response[kind]();
  } catch (cause) {
    throw failure(response.status, {}, cause);
  }
}

function failure(status, data, cause) {
  const error = new Error(data.error || "Something went wrong. Please try again.", { cause });
  error.status = status;
  error.fields = data.fields || {};
  error.companies = data.companies;
  return error;
}
