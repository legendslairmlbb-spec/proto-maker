// Tiruan minimal untuk memeriksa sintaks, bukan pustaka asli.
#pragma once
#include <string>
#include <cmath>
#include <cstdint>
using std::isnan;
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define INPUT 0
#define INPUT_PULLUP 2
enum {A0=14,A1,A2,A3,A4,A5};
struct String{std::string s; String(){} String(const char*c):s(c){} String(float f,int d):s(std::to_string(f)){} String(int v):s(std::to_string(v)){} String operator+(const String&o)const{return String((s+o.s).c_str());} String operator+(const char*o)const{return String((s+o).c_str());} String&operator+=(const String&o){s+=o.s;return*this;} String substring(int a,int b)const{return*this;} };
inline String operator+(const char*a,const String&b){return String((std::string(a)+b.s).c_str());}
struct Ser{void begin(int){} void println(const String&){} void println(const char*){}} ; extern Ser Serial;
void pinMode(int,int); void digitalWrite(int,int); int digitalRead(int); int analogRead(int); void delay(int); void delayMicroseconds(int); unsigned long millis(); unsigned long pulseIn(int,int,unsigned long); long map(long,long,long,long,long);
#define constrain(a,b,c) ((a)<(b)?(b):((a)>(c)?(c):(a)))
