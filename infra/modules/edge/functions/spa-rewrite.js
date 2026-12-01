// CloudFront Function, viewer request, on the SPA (infra-baseline 3.8; design: Edge).
//
// A path whose last segment has no "." is a route of the single-page app, so it is
// served /index.html; files keep their path. Done here rather than with CloudFront
// error responses, which would also turn the API's 403 and 404 into index.html.
function handler(event) {
  var request = event.request;
  var last = request.uri.split("/").pop();
  if (last.indexOf(".") === -1) {
    request.uri = "/index.html";
  }
  return request;
}
