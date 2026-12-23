// Tiruan minimal untuk memeriksa sintaks, bukan pustaka asli.
#pragma once
#include <Arduino.h>
typedef void(*H)(); struct WebServer{WebServer(int){} void on(const char*,H){} void send(int,const char*,const String&){} void begin(){} void handleClient(){}};
