// The few calls of Arduino's WebServer the handlers use (header, arg, method,
// send, sendHeader, send_P), on top of ESP-IDF's HTTP server, which can also
// serve HTTPS (esp_https_server). One request at a time: the server task runs
// each handler to completion, and dispatch() in the sketch serializes them.
#pragma once
#include <Arduino.h>
#include <memory>
#include <esp_http_server.h>
#include <esp_https_server.h>

class Request {
public:
  httpd_req_t *r = nullptr;
  String body;

  String header(const char *name) const {
    size_t n = httpd_req_get_hdr_value_len(r, name);
    if (n == 0) return String();
    std::unique_ptr<char[]> buf(new char[n + 1]);
    if (httpd_req_get_hdr_value_str(r, name, buf.get(), n + 1) != ESP_OK) return String();
    return String(buf.get());
  }
  const String &arg(const char *) const { return body; }  // only "plain" (the body) is used
  int method() const { return r->method; }
  // The value must stay valid until the response is sent (use literals).
  void sendHeader(const char *name, const char *value) { httpd_resp_set_hdr(r, name, value); }
  void send(int status, const char *type, const String &content) {
    send_P(status, type, content.c_str(), content.length());
  }
  void send_P(int status, const char *type, const char *content, ssize_t len = HTTPD_RESP_USE_STRLEN) {
    httpd_resp_set_status(r, statusLine(status));
    httpd_resp_set_type(r, type);
    httpd_resp_send(r, content, len);
  }

  static const char *statusLine(int s) {
    switch (s) {
      case 200: return "200 OK";
      case 400: return "400 Bad Request";
      case 401: return "401 Unauthorized";
      case 404: return "404 Not Found";
      case 405: return "405 Method Not Allowed";
      case 413: return "413 Payload Too Large";
      case 422: return "422 Unprocessable Entity";
      case 503: return "503 Service Unavailable";
      default: return "500 Internal Server Error";
    }
  }
};
