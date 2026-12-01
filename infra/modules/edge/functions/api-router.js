// CloudFront Function, viewer request, on /api/* (infra-baseline 3.8; design: Edge;
// requirements 6.2, 6.3).
//
// /api/{service}/{rest} -> /{rest}, with the header X-Hasoub-Service: {service}, which
// the load balancer routes on. 404 when {service} is not a public prefix, or when
// {rest}, decoded and with empty and "." segments removed, starts with "internal" or
// holds a ".." segment. The prefixes are the SPA's (frontend/vite.config.ts).
var SERVICES = { identity: true, candidates: true, jobs: true, applications: true, ai: true };

function notFound() {
  return { statusCode: 404, statusDescription: "Not Found" };
}

function handler(event) {
  var request = event.request;
  var match = /^\/api\/([^/]+)(\/.*)?$/.exec(request.uri);
  if (!match || SERVICES[match[1]] !== true) {
    return notFound();
  }
  var rest = match[2] || "/";

  var decoded;
  try {
    decoded = decodeURIComponent(rest);
  } catch (e) {
    return notFound();
  }
  var segments = decoded.split("/").filter(function (s) {
    return s !== "" && s !== ".";
  });
  if (segments.indexOf("..") !== -1 || segments[0] === "internal") {
    return notFound();
  }

  request.uri = rest;
  request.headers["x-hasoub-service"] = { value: match[1] };
  return request;
}
