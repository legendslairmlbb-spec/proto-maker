// Tiruan minimal untuk memeriksa sintaks, bukan pustaka asli.
#pragma once
#include <Arduino.h>
#define DHT22 22
struct DHT{DHT(int,int){} void begin(){} float readTemperature(){return 0;} float readHumidity(){return 0;}};
