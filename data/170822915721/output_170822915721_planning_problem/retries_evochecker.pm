dtmc

evolve int human1_maxRetry_collect_samples_row03 [0..3];
evolve int human1_maxRetry_collect_samples_row04 [0..3];
evolve int human2_maxRetry_collect_samples_row01 [0..3];
evolve int human2_maxRetry_collect_samples_row02 [0..3];
evolve int drone1_maxRetry_collect_images_row04 [0..2];
evolve int drone1_maxRetry_collect_images_row02 [0..2];
evolve int drone1_maxRetry_collect_images_row03 [0..2];
evolve int drone1_maxRetry_collect_images_row01 [0..2];
evolve int drone2_maxRetry_collect_thermal_row02 [0..2];
evolve int drone2_maxRetry_collect_thermal_row04 [0..2];
evolve int drone2_maxRetry_collect_thermal_row01 [0..2];
evolve int drone2_maxRetry_collect_thermal_row03 [0..2];

const double e = 2.718281828459045;
formula p_human1_maxRetry_collect_samples_row03 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_human1_maxRetry_collect_samples_row04 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_human2_maxRetry_collect_samples_row01 = 2 * (1 - 0.97) / (1 + 1 / pow(e, human2_retry * 1)) + (2 * 0.97 - 1);
formula p_human2_maxRetry_collect_samples_row02 = 2 * (1 - 0.97) / (1 + 1 / pow(e, human2_retry * 1)) + (2 * 0.97 - 1);
formula p_drone1_maxRetry_collect_images_row04 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone1_maxRetry_collect_images_row02 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone1_maxRetry_collect_images_row03 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone1_maxRetry_collect_images_row01 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone2_maxRetry_collect_thermal_row02 = 2 * (1 - 0.9) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.9 - 1);
formula p_drone2_maxRetry_collect_thermal_row04 = 2 * (1 - 0.9) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.9 - 1);
formula p_drone2_maxRetry_collect_thermal_row01 = 2 * (1 - 0.9) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.9 - 1);
formula p_drone2_maxRetry_collect_thermal_row03 = 2 * (1 - 0.9) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.9 - 1);

const int human1_final = 6;
const int human1_fail = 7;
const int human2_final = 4;
const int human2_fail = 5;
const int drone1_final = 10;
const int drone1_fail = 11;
const int drone2_final = 14;
const int drone2_fail = 15;

module human1_plan
  human1 : [0..human1_fail] init 0;
  human1_retry : [0..3] init 0;
  [human1_0] human1=0 -> 1 : (human1'=1);
  [human1_1] human1=1 -> 1 : (human1'=2);
  [human1_2] human1=2 -> 1 : (human1'=3);
  [human1_3] human1=3 & human1_retry < human1_maxRetry_collect_samples_row03 -> p_human1_maxRetry_collect_samples_row03 : (human1'=4) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row03) : (human1_retry'=human1_retry+1);
  [human1_3] human1=3 & human1_retry >= human1_maxRetry_collect_samples_row03 -> p_human1_maxRetry_collect_samples_row03 : (human1'=4) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row03) : (human1'=human1_fail) & (human1_retry'=0);
  [human1_4] human1=4 -> 1 : (human1'=5);
  [human1_5] human1=5 & human1_retry < human1_maxRetry_collect_samples_row04 -> p_human1_maxRetry_collect_samples_row04 : (human1'=6) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row04) : (human1_retry'=human1_retry+1);
  [human1_5] human1=5 & human1_retry >= human1_maxRetry_collect_samples_row04 -> p_human1_maxRetry_collect_samples_row04 : (human1'=6) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row04) : (human1'=human1_fail) & (human1_retry'=0);
  [] human1>=human1_final -> 1 : true;
endmodule

module human2_plan
  human2 : [0..human2_fail] init 0;
  human2_retry : [0..3] init 0;
  [human2_0] human2=0 -> 1 : (human2'=1);
  [human2_1] human2=1 & human2_retry < human2_maxRetry_collect_samples_row01 -> p_human2_maxRetry_collect_samples_row01 : (human2'=2) & (human2_retry'=0) + (1 - p_human2_maxRetry_collect_samples_row01) : (human2_retry'=human2_retry+1);
  [human2_1] human2=1 & human2_retry >= human2_maxRetry_collect_samples_row01 -> p_human2_maxRetry_collect_samples_row01 : (human2'=2) & (human2_retry'=0) + (1 - p_human2_maxRetry_collect_samples_row01) : (human2'=human2_fail) & (human2_retry'=0);
  [human2_2] human2=2 -> 1 : (human2'=3);
  [human2_3] human2=3 & human2_retry < human2_maxRetry_collect_samples_row02 -> p_human2_maxRetry_collect_samples_row02 : (human2'=4) & (human2_retry'=0) + (1 - p_human2_maxRetry_collect_samples_row02) : (human2_retry'=human2_retry+1);
  [human2_3] human2=3 & human2_retry >= human2_maxRetry_collect_samples_row02 -> p_human2_maxRetry_collect_samples_row02 : (human2'=4) & (human2_retry'=0) + (1 - p_human2_maxRetry_collect_samples_row02) : (human2'=human2_fail) & (human2_retry'=0);
  [] human2>=human2_final -> 1 : true;
endmodule

module drone1_plan
  drone1 : [0..drone1_fail] init 0;
  drone1_retry : [0..2] init 0;
  [drone1_0] drone1=0 -> 1 : (drone1'=1);
  [drone1_1] drone1=1 & drone1_retry < drone1_maxRetry_collect_images_row04 -> p_drone1_maxRetry_collect_images_row04 : (drone1'=2) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row04) : (drone1_retry'=drone1_retry+1);
  [drone1_1] drone1=1 & drone1_retry >= drone1_maxRetry_collect_images_row04 -> p_drone1_maxRetry_collect_images_row04 : (drone1'=2) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row04) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_2] drone1=2 -> 1 : (drone1'=3);
  [drone1_3] drone1=3 -> 1 : (drone1'=4);
  [drone1_4] drone1=4 & drone1_retry < drone1_maxRetry_collect_images_row02 -> p_drone1_maxRetry_collect_images_row02 : (drone1'=5) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row02) : (drone1_retry'=drone1_retry+1);
  [drone1_4] drone1=4 & drone1_retry >= drone1_maxRetry_collect_images_row02 -> p_drone1_maxRetry_collect_images_row02 : (drone1'=5) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row02) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_5] drone1=5 -> 1 : (drone1'=6);
  [drone1_6] drone1=6 & drone1_retry < drone1_maxRetry_collect_images_row03 -> p_drone1_maxRetry_collect_images_row03 : (drone1'=7) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row03) : (drone1_retry'=drone1_retry+1);
  [drone1_6] drone1=6 & drone1_retry >= drone1_maxRetry_collect_images_row03 -> p_drone1_maxRetry_collect_images_row03 : (drone1'=7) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row03) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_7] drone1=7 -> 1 : (drone1'=8);
  [drone1_8] drone1=8 -> 1 : (drone1'=9);
  [drone1_9] drone1=9 & drone1_retry < drone1_maxRetry_collect_images_row01 -> p_drone1_maxRetry_collect_images_row01 : (drone1'=10) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row01) : (drone1_retry'=drone1_retry+1);
  [drone1_9] drone1=9 & drone1_retry >= drone1_maxRetry_collect_images_row01 -> p_drone1_maxRetry_collect_images_row01 : (drone1'=10) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row01) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [] drone1>=drone1_final -> 1 : true;
endmodule

module drone2_plan
  drone2 : [0..drone2_fail] init 0;
  drone2_retry : [0..2] init 0;
  [drone2_0] drone2=0 -> 1 : (drone2'=1);
  [drone2_1] drone2=1 -> 1 : (drone2'=2);
  [drone2_2] drone2=2 & drone2_retry < drone2_maxRetry_collect_thermal_row02 -> p_drone2_maxRetry_collect_thermal_row02 : (drone2'=3) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row02) : (drone2_retry'=drone2_retry+1);
  [drone2_2] drone2=2 & drone2_retry >= drone2_maxRetry_collect_thermal_row02 -> p_drone2_maxRetry_collect_thermal_row02 : (drone2'=3) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row02) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_3] drone2=3 -> 1 : (drone2'=4);
  [drone2_4] drone2=4 -> 1 : (drone2'=5);
  [drone2_5] drone2=5 -> 1 : (drone2'=6);
  [drone2_6] drone2=6 & drone2_retry < drone2_maxRetry_collect_thermal_row04 -> p_drone2_maxRetry_collect_thermal_row04 : (drone2'=7) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row04) : (drone2_retry'=drone2_retry+1);
  [drone2_6] drone2=6 & drone2_retry >= drone2_maxRetry_collect_thermal_row04 -> p_drone2_maxRetry_collect_thermal_row04 : (drone2'=7) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row04) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_7] drone2=7 -> 1 : (drone2'=8);
  [drone2_8] drone2=8 -> 1 : (drone2'=9);
  [drone2_9] drone2=9 -> 1 : (drone2'=10);
  [drone2_10] drone2=10 & drone2_retry < drone2_maxRetry_collect_thermal_row01 -> p_drone2_maxRetry_collect_thermal_row01 : (drone2'=11) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row01) : (drone2_retry'=drone2_retry+1);
  [drone2_10] drone2=10 & drone2_retry >= drone2_maxRetry_collect_thermal_row01 -> p_drone2_maxRetry_collect_thermal_row01 : (drone2'=11) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row01) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_11] drone2=11 -> 1 : (drone2'=12);
  [drone2_12] drone2=12 -> 1 : (drone2'=13);
  [drone2_13] drone2=13 & drone2_retry < drone2_maxRetry_collect_thermal_row03 -> p_drone2_maxRetry_collect_thermal_row03 : (drone2'=14) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row03) : (drone2_retry'=drone2_retry+1);
  [drone2_13] drone2=13 & drone2_retry >= drone2_maxRetry_collect_thermal_row03 -> p_drone2_maxRetry_collect_thermal_row03 : (drone2'=14) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row03) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [] drone2>=drone2_final -> 1 : true;
endmodule

rewards "time"
  [human1_0] true : 0.090581;
  [human1_1] true : 0.188808;
  [human1_2] true : 0.191909;
  [human1_3] true : 1.920804;
  [human1_4] true : 0.275258;
  [human1_5] true : 1.919903;
  [human2_0] true : 0.095739;
  [human2_1] true : 2.159969;
  [human2_2] true : 0.160671;
  [human2_3] true : 2.160425;
  [drone1_0] true : 0.040548;
  [drone1_1] true : 0.79916;
  [drone1_2] true : 0.013477;
  [drone1_3] true : 0.012548;
  [drone1_4] true : 0.799357;
  [drone1_5] true : 0.0123;
  [drone1_6] true : 0.799535;
  [drone1_7] true : 0.012548;
  [drone1_8] true : 0.011934;
  [drone1_9] true : 0.799189;
  [drone2_0] true : 0.011348;
  [drone2_1] true : 0.012278;
  [drone2_2] true : 1.000997;
  [drone2_3] true : 0.080016;
  [drone2_4] true : 0.0123;
  [drone2_5] true : 0.013026;
  [drone2_6] true : 1.000749;
  [drone2_7] true : 0.013477;
  [drone2_8] true : 0.012548;
  [drone2_9] true : 0.011934;
  [drone2_10] true : 1.000786;
  [drone2_11] true : 0.012278;
  [drone2_12] true : 0.0123;
  [drone2_13] true : 1.001219;
endrewards

rewards "fatigue"
  [human1_3] true : 0.2401;
  [human1_5] true : 0.239988;
  [human2_1] true : 0.239997;
  [human2_3] true : 0.240047;
endrewards
