# Kanpur Digital Twin: private service checks the VMS session for every asset.
location = /digital-twin {
  absolute_redirect off;
  return 302 /digital-twin/;
}
location ^~ /digital-twin/ {
  resolver 127.0.0.11 valid=15s ipv6=off;
  set $twin_service kanpur-digital-twin:8080;
  proxy_pass http://$twin_service;
  proxy_set_header Host $host;
  proxy_set_header Cookie $http_cookie;
  proxy_set_header Authorization "";
  proxy_buffering off;
  proxy_redirect off;
  proxy_http_version 1.1;
  proxy_set_header Connection "";
}
