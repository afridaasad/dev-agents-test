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
  let response;
  try {
    response = await fetch("api/" + path, options);
  } catch (cause) {
    throw failure(0, { error: "Could not reach the app. Check your connection and try again." }, cause);
  }
  let data;
  try {
    data = await response.json();
  } catch (cause) {
    throw failure(response.status, {}, cause);
  }
  if (!response.ok) throw failure(response.status, data);
  return data;
}

function failure(status, data, cause) {
  const error = new Error(data.error || "Something went wrong. Please try again.", { cause });
  error.status = status;
  error.fields = data.fields || {};
  error.companies = data.companies;
  return error;
}
