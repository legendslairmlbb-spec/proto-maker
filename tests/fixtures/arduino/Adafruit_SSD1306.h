// Tiruan minimal untuk memeriksa sintaks, bukan pustaka asli.
#pragma once
#include <Arduino.h>
#include <Wire.h>
#define SSD1306_SWITCHCAPVCC 1
#define SSD1306_WHITE 1
struct Adafruit_SSD1306{Adafruit_SSD1306(int,int,TwoWire*,int){} bool begin(int,int){return 1;} void clearDisplay(){} void setTextColor(int){} void setTextSize(int){} void setCursor(int,int){} void display(){} void println(const String&){} void println(){}};
