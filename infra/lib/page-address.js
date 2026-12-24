// Every page is drawn by index.html, so addresses that aren't files get that file.
function handler(event) {
  var request = event.request;
  var lastPart = request.uri.split('/').pop();
  if (!lastPart.includes('.')) request.uri = '/index.html';
  return request;
}
