dtmc

evolve int human1_maxRetry_monitor_lowAltitude_row03 [0..3];
evolve int human1_maxRetry_monitor_lowAltitude_row04 [0..3];
evolve int human2_maxRetry_monitor_lowAltitude_row01 [0..3];
evolve int human2_maxRetry_monitor_lowAltitude_row02 [0..3];
evolve int drone1_maxRetry_monitor_lowAltitude_row05 [0..2];
evolve int drone1_maxRetry_monitor_highAltitude_row07 [0..2];
evolve int drone1_maxRetry_monitor_highAltitude_row10 [0..2];
evolve int drone2_maxRetry_monitor_lowAltitude_row06 [0..2];
evolve int drone2_maxRetry_monitor_highAltitude_row08 [0..2];
evolve int drone2_maxRetry_monitor_highAltitude_row09 [0..2];

const double e = 2.718281828459045;
formula p_human1_maxRetry_monitor_lowAltitude_row03 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_human1_maxRetry_monitor_lowAltitude_row04 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_human2_maxRetry_monitor_lowAltitude_row01 = 2 * (1 - 0.97) / (1 + 1 / pow(e, human2_retry * 1)) + (2 * 0.97 - 1);
formula p_human2_maxRetry_monitor_lowAltitude_row02 = 2 * (1 - 0.97) / (1 + 1 / pow(e, human2_retry * 1)) + (2 * 0.97 - 1);
formula p_drone1_maxRetry_monitor_lowAltitude_row05 = 2 * (1 - 0.93) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.93 - 1);
formula p_drone1_maxRetry_monitor_highAltitude_row07 = 2 * (1 - 0.9) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.9 - 1);
formula p_drone1_maxRetry_monitor_highAltitude_row10 = 2 * (1 - 0.9) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.9 - 1);
formula p_drone2_maxRetry_monitor_lowAltitude_row06 = 2 * (1 - 0.93) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.93 - 1);
formula p_drone2_maxRetry_monitor_highAltitude_row08 = 2 * (1 - 0.9) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.9 - 1);
formula p_drone2_maxRetry_monitor_highAltitude_row09 = 2 * (1 - 0.9) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.9 - 1);

const int human1_final = 6;
const int human1_fail = 7;
const int human2_final = 4;
const int human2_fail = 5;
const int drone1_final = 13;
const int drone1_fail = 14;
const int drone2_final = 12;
const int drone2_fail = 13;

module human1_plan
  human1 : [0..human1_fail] init 0;
  human1_retry : [0..3] init 0;
  [human1_0] human1=0 -> 1 : (human1'=1);
  [human1_1] human1=1 -> 1 : (human1'=2);
  [human1_2] human1=2 -> 1 : (human1'=3);
  [human1_3] human1=3 & human1_retry < human1_maxRetry_monitor_lowAltitude_row03 -> p_human1_maxRetry_monitor_lowAltitude_row03 : (human1'=4) & (human1_retry'=0) + (1 - p_human1_maxRetry_monitor_lowAltitude_row03) : (human1_retry'=human1_retry+1);
  [human1_3] human1=3 & human1_retry >= human1_maxRetry_monitor_lowAltitude_row03 -> p_human1_maxRetry_monitor_lowAltitude_row03 : (human1'=4) & (human1_retry'=0) + (1 - p_human1_maxRetry_monitor_lowAltitude_row03) : (human1'=human1_fail) & (human1_retry'=0);
  [human1_4] human1=4 -> 1 : (human1'=5);
  [human1_5] human1=5 & human1_retry < human1_maxRetry_monitor_lowAltitude_row04 -> p_human1_maxRetry_monitor_lowAltitude_row04 : (human1'=6) & (human1_retry'=0) + (1 - p_human1_maxRetry_monitor_lowAltitude_row04) : (human1_retry'=human1_retry+1);
  [human1_5] human1=5 & human1_retry >= human1_maxRetry_monitor_lowAltitude_row04 -> p_human1_maxRetry_monitor_lowAltitude_row04 : (human1'=6) & (human1_retry'=0) + (1 - p_human1_maxRetry_monitor_lowAltitude_row04) : (human1'=human1_fail) & (human1_retry'=0);
  [] human1>=human1_final -> 1 : true;
endmodule

module human2_plan
  human2 : [0..human2_fail] init 0;
  human2_retry : [0..3] init 0;
  [human2_0] human2=0 -> 1 : (human2'=1);
  [human2_1] human2=1 & human2_retry < human2_maxRetry_monitor_lowAltitude_row01 -> p_human2_maxRetry_monitor_lowAltitude_row01 : (human2'=2) & (human2_retry'=0) + (1 - p_human2_maxRetry_monitor_lowAltitude_row01) : (human2_retry'=human2_retry+1);
  [human2_1] human2=1 & human2_retry >= human2_maxRetry_monitor_lowAltitude_row01 -> p_human2_maxRetry_monitor_lowAltitude_row01 : (human2'=2) & (human2_retry'=0) + (1 - p_human2_maxRetry_monitor_lowAltitude_row01) : (human2'=human2_fail) & (human2_retry'=0);
  [human2_2] human2=2 -> 1 : (human2'=3);
  [human2_3] human2=3 & human2_retry < human2_maxRetry_monitor_lowAltitude_row02 -> p_human2_maxRetry_monitor_lowAltitude_row02 : (human2'=4) & (human2_retry'=0) + (1 - p_human2_maxRetry_monitor_lowAltitude_row02) : (human2_retry'=human2_retry+1);
  [human2_3] human2=3 & human2_retry >= human2_maxRetry_monitor_lowAltitude_row02 -> p_human2_maxRetry_monitor_lowAltitude_row02 : (human2'=4) & (human2_retry'=0) + (1 - p_human2_maxRetry_monitor_lowAltitude_row02) : (human2'=human2_fail) & (human2_retry'=0);
  [] human2>=human2_final -> 1 : true;
endmodule

module drone1_plan
  drone1 : [0..drone1_fail] init 0;
  drone1_retry : [0..2] init 0;
  [drone1_0] drone1=0 -> 1 : (drone1'=1);
  [drone1_1] drone1=1 -> 1 : (drone1'=2);
  [drone1_2] drone1=2 -> 1 : (drone1'=3);
  [drone1_3] drone1=3 -> 1 : (drone1'=4);
  [drone1_4] drone1=4 -> 1 : (drone1'=5);
  [drone1_5] drone1=5 & drone1_retry < drone1_maxRetry_monitor_lowAltitude_row05 -> p_drone1_maxRetry_monitor_lowAltitude_row05 : (drone1'=6) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_monitor_lowAltitude_row05) : (drone1_retry'=drone1_retry+1);
  [drone1_5] drone1=5 & drone1_retry >= drone1_maxRetry_monitor_lowAltitude_row05 -> p_drone1_maxRetry_monitor_lowAltitude_row05 : (drone1'=6) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_monitor_lowAltitude_row05) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_6] drone1=6 -> 1 : (drone1'=7);
  [drone1_7] drone1=7 -> 1 : (drone1'=8);
  [drone1_8] drone1=8 & drone1_retry < drone1_maxRetry_monitor_highAltitude_row07 -> p_drone1_maxRetry_monitor_highAltitude_row07 : (drone1'=9) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_monitor_highAltitude_row07) : (drone1_retry'=drone1_retry+1);
  [drone1_8] drone1=8 & drone1_retry >= drone1_maxRetry_monitor_highAltitude_row07 -> p_drone1_maxRetry_monitor_highAltitude_row07 : (drone1'=9) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_monitor_highAltitude_row07) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_9] drone1=9 -> 1 : (drone1'=10);
  [drone1_10] drone1=10 -> 1 : (drone1'=11);
  [drone1_11] drone1=11 -> 1 : (drone1'=12);
  [drone1_12] drone1=12 & drone1_retry < drone1_maxRetry_monitor_highAltitude_row10 -> p_drone1_maxRetry_monitor_highAltitude_row10 : (drone1'=13) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_monitor_highAltitude_row10) : (drone1_retry'=drone1_retry+1);
  [drone1_12] drone1=12 & drone1_retry >= drone1_maxRetry_monitor_highAltitude_row10 -> p_drone1_maxRetry_monitor_highAltitude_row10 : (drone1'=13) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_monitor_highAltitude_row10) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [] drone1>=drone1_final -> 1 : true;
endmodule

module drone2_plan
  drone2 : [0..drone2_fail] init 0;
  drone2_retry : [0..2] init 0;
  [drone2_0] drone2=0 -> 1 : (drone2'=1);
  [drone2_1] drone2=1 -> 1 : (drone2'=2);
  [drone2_2] drone2=2 -> 1 : (drone2'=3);
  [drone2_3] drone2=3 -> 1 : (drone2'=4);
  [drone2_4] drone2=4 -> 1 : (drone2'=5);
  [drone2_5] drone2=5 -> 1 : (drone2'=6);
  [drone2_6] drone2=6 & drone2_retry < drone2_maxRetry_monitor_lowAltitude_row06 -> p_drone2_maxRetry_monitor_lowAltitude_row06 : (drone2'=7) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_monitor_lowAltitude_row06) : (drone2_retry'=drone2_retry+1);
  [drone2_6] drone2=6 & drone2_retry >= drone2_maxRetry_monitor_lowAltitude_row06 -> p_drone2_maxRetry_monitor_lowAltitude_row06 : (drone2'=7) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_monitor_lowAltitude_row06) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_7] drone2=7 -> 1 : (drone2'=8);
  [drone2_8] drone2=8 -> 1 : (drone2'=9);
  [drone2_9] drone2=9 & drone2_retry < drone2_maxRetry_monitor_highAltitude_row08 -> p_drone2_maxRetry_monitor_highAltitude_row08 : (drone2'=10) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_monitor_highAltitude_row08) : (drone2_retry'=drone2_retry+1);
  [drone2_9] drone2=9 & drone2_retry >= drone2_maxRetry_monitor_highAltitude_row08 -> p_drone2_maxRetry_monitor_highAltitude_row08 : (drone2'=10) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_monitor_highAltitude_row08) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_10] drone2=10 -> 1 : (drone2'=11);
  [drone2_11] drone2=11 & drone2_retry < drone2_maxRetry_monitor_highAltitude_row09 -> p_drone2_maxRetry_monitor_highAltitude_row09 : (drone2'=12) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_monitor_highAltitude_row09) : (drone2_retry'=drone2_retry+1);
  [drone2_11] drone2=11 & drone2_retry >= drone2_maxRetry_monitor_highAltitude_row09 -> p_drone2_maxRetry_monitor_highAltitude_row09 : (drone2'=12) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_monitor_highAltitude_row09) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [] drone2>=drone2_final -> 1 : true;
endmodule

rewards "time"
  [human1_0] true : 0.346082;
  [human1_1] true : 0.303645;
  [human1_2] true : 0.303558;
  [human1_3] true : 7.256306;
  [human1_4] true : 0.304013;
  [human1_5] true : 7.333712;
  [human2_0] true : 0.36069;
  [human2_1] true : 8.338634;
  [human2_2] true : 0.311861;
  [human2_3] true : 8.546296;
  [drone1_0] true : 0.032138;
  [drone1_1] true : 0.011802;
  [drone1_2] true : 0.011783;
  [drone1_3] true : 0.011779;
  [drone1_4] true : 0.011783;
  [drone1_5] true : 5.443353;
  [drone1_6] true : 0.011834;
  [drone1_7] true : 0.16874;
  [drone1_8] true : 6.65426;
  [drone1_9] true : 0.011756;
  [drone1_10] true : 0.011806;
  [drone1_11] true : 0.011779;
  [drone1_12] true : 6.145614;
  [drone2_0] true : 0.032138;
  [drone2_1] true : 0.011802;
  [drone2_2] true : 0.011783;
  [drone2_3] true : 0.011779;
  [drone2_4] true : 0.011783;
  [drone2_5] true : 0.011802;
  [drone2_6] true : 5.404811;
  [drone2_7] true : 0.16874;
  [drone2_8] true : 0.01231;
  [drone2_9] true : 6.506563;
  [drone2_10] true : 0.011806;
  [drone2_11] true : 6.330069;
endrewards

rewards "fatigue"
  [human1_3] true : 0.725631;
  [human1_5] true : 0.733371;
  [human2_1] true : 0.694886;
  [human2_3] true : 0.712191;
endrewards
