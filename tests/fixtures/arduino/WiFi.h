// Tiruan minimal untuk memeriksa sintaks, bukan pustaka asli.
#pragma once
#include <Arduino.h>
#define WL_CONNECTED 3
struct IP{String toString(){return "";}}; struct W{void begin(const char*,const char*){} int status(){return 3;} IP localIP(){return IP();}}; extern W WiFi;
