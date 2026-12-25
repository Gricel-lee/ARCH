dtmc

evolve int human1_maxRetry_collect_images_row02 [0..3];
evolve int human1_maxRetry_collect_images_row04 [0..3];
evolve int drone1_maxRetry_collect_images_row01 [0..2];
evolve int drone1_maxRetry_collect_images_row03 [0..2];
evolve int drone1_maxRetry_collect_images_row05 [0..2];
evolve int drone2_maxRetry_collect_images_row06 [0..2];
evolve int drone2_maxRetry_collect_images_row07 [0..2];
evolve int drone2_maxRetry_collect_images_row08 [0..2];

const double e = 2.718281828459045;
formula p_human1_maxRetry_collect_images_row02 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_human1_maxRetry_collect_images_row04 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_drone1_maxRetry_collect_images_row01 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone1_maxRetry_collect_images_row03 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone1_maxRetry_collect_images_row05 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone2_maxRetry_collect_images_row06 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.92 - 1);
formula p_drone2_maxRetry_collect_images_row07 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.92 - 1);
formula p_drone2_maxRetry_collect_images_row08 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.92 - 1);

const int human1_final = 6;
const int human1_fail = 7;
const int drone1_final = 8;
const int drone1_fail = 9;
const int drone2_final = 8;
const int drone2_fail = 9;

module human1_plan
  human1 : [0..human1_fail] init 0;
  human1_retry : [0..3] init 0;
  [human1_0] human1=0 -> 1 : (human1'=1);
  [human1_1] human1=1 -> 1 : (human1'=2);
  [human1_2] human1=2 & human1_retry < human1_maxRetry_collect_images_row02 -> p_human1_maxRetry_collect_images_row02 : (human1'=3) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_images_row02) : (human1_retry'=human1_retry+1);
  [human1_2] human1=2 & human1_retry >= human1_maxRetry_collect_images_row02 -> p_human1_maxRetry_collect_images_row02 : (human1'=3) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_images_row02) : (human1'=human1_fail) & (human1_retry'=0);
  [human1_3] human1=3 -> 1 : (human1'=4);
  [human1_4] human1=4 -> 1 : (human1'=5);
  [human1_5] human1=5 & human1_retry < human1_maxRetry_collect_images_row04 -> p_human1_maxRetry_collect_images_row04 : (human1'=6) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_images_row04) : (human1_retry'=human1_retry+1);
  [human1_5] human1=5 & human1_retry >= human1_maxRetry_collect_images_row04 -> p_human1_maxRetry_collect_images_row04 : (human1'=6) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_images_row04) : (human1'=human1_fail) & (human1_retry'=0);
  [] human1>=human1_final -> 1 : true;
endmodule

module drone1_plan
  drone1 : [0..drone1_fail] init 0;
  drone1_retry : [0..2] init 0;
  [drone1_0] drone1=0 -> 1 : (drone1'=1);
  [drone1_1] drone1=1 & drone1_retry < drone1_maxRetry_collect_images_row01 -> p_drone1_maxRetry_collect_images_row01 : (drone1'=2) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row01) : (drone1_retry'=drone1_retry+1);
  [drone1_1] drone1=1 & drone1_retry >= drone1_maxRetry_collect_images_row01 -> p_drone1_maxRetry_collect_images_row01 : (drone1'=2) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row01) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_2] drone1=2 -> 1 : (drone1'=3);
  [drone1_3] drone1=3 -> 1 : (drone1'=4);
  [drone1_4] drone1=4 & drone1_retry < drone1_maxRetry_collect_images_row03 -> p_drone1_maxRetry_collect_images_row03 : (drone1'=5) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row03) : (drone1_retry'=drone1_retry+1);
  [drone1_4] drone1=4 & drone1_retry >= drone1_maxRetry_collect_images_row03 -> p_drone1_maxRetry_collect_images_row03 : (drone1'=5) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row03) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_5] drone1=5 -> 1 : (drone1'=6);
  [drone1_6] drone1=6 -> 1 : (drone1'=7);
  [drone1_7] drone1=7 & drone1_retry < drone1_maxRetry_collect_images_row05 -> p_drone1_maxRetry_collect_images_row05 : (drone1'=8) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row05) : (drone1_retry'=drone1_retry+1);
  [drone1_7] drone1=7 & drone1_retry >= drone1_maxRetry_collect_images_row05 -> p_drone1_maxRetry_collect_images_row05 : (drone1'=8) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row05) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [] drone1>=drone1_final -> 1 : true;
endmodule

module drone2_plan
  drone2 : [0..drone2_fail] init 0;
  drone2_retry : [0..2] init 0;
  [drone2_0] drone2=0 -> 1 : (drone2'=1);
  [drone2_1] drone2=1 -> 1 : (drone2'=2);
  [drone2_2] drone2=2 -> 1 : (drone2'=3);
  [drone2_3] drone2=3 & drone2_retry < drone2_maxRetry_collect_images_row06 -> p_drone2_maxRetry_collect_images_row06 : (drone2'=4) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row06) : (drone2_retry'=drone2_retry+1);
  [drone2_3] drone2=3 & drone2_retry >= drone2_maxRetry_collect_images_row06 -> p_drone2_maxRetry_collect_images_row06 : (drone2'=4) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row06) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_4] drone2=4 -> 1 : (drone2'=5);
  [drone2_5] drone2=5 & drone2_retry < drone2_maxRetry_collect_images_row07 -> p_drone2_maxRetry_collect_images_row07 : (drone2'=6) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row07) : (drone2_retry'=drone2_retry+1);
  [drone2_5] drone2=5 & drone2_retry >= drone2_maxRetry_collect_images_row07 -> p_drone2_maxRetry_collect_images_row07 : (drone2'=6) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row07) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_6] drone2=6 -> 1 : (drone2'=7);
  [drone2_7] drone2=7 & drone2_retry < drone2_maxRetry_collect_images_row08 -> p_drone2_maxRetry_collect_images_row08 : (drone2'=8) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row08) : (drone2_retry'=drone2_retry+1);
  [drone2_7] drone2=7 & drone2_retry >= drone2_maxRetry_collect_images_row08 -> p_drone2_maxRetry_collect_images_row08 : (drone2'=8) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row08) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [] drone2>=drone2_final -> 1 : true;
endmodule

rewards "time"
  [human1_0] true : 0.379273;
  [human1_1] true : 0.168999;
  [human1_2] true : 12.593594;
  [human1_3] true : 0.175942;
  [human1_4] true : 0.171333;
  [human1_5] true : 12.9327;
  [drone1_0] true : 0.03944;
  [drone1_1] true : 8.548081;
  [drone1_2] true : 0.013271;
  [drone1_3] true : 0.012307;
  [drone1_4] true : 8.891383;
  [drone1_5] true : 0.010772;
  [drone1_6] true : 0.01078;
  [drone1_7] true : 8.993815;
  [drone2_0] true : 0.062907;
  [drone2_1] true : 0.01078;
  [drone2_2] true : 0.010772;
  [drone2_3] true : 8.936026;
  [drone2_4] true : 0.011864;
  [drone2_5] true : 8.811969;
  [drone2_6] true : 0.01078;
  [drone2_7] true : 8.635167;
endrewards

rewards "fatigue"
  [human1_2] true : 1.049466;
  [human1_5] true : 1.077725;
endrewards
