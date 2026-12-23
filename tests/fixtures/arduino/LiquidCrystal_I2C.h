// Tiruan minimal untuk memeriksa sintaks, bukan pustaka asli.
#pragma once
#include <Arduino.h>
struct LiquidCrystal_I2C{LiquidCrystal_I2C(int,int,int){} void init(){} void backlight(){} void clear(){} void setCursor(int,int){} void print(const String&){}};
