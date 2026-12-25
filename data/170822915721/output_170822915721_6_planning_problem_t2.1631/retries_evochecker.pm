dtmc

evolve int human1_maxRetry_collect_samples_row02 [0..3];
evolve int human2_maxRetry_collect_samples_row04 [0..3];
evolve int drone1_maxRetry_collect_images_row03 [0..2];
evolve int drone2_maxRetry_collect_thermal_row01 [0..2];
evolve int drone2_maxRetry_collect_thermal_row03 [0..2];

const double e = 2.718281828459045;
formula p_human1_maxRetry_collect_samples_row02 = 2 * (1 - 0.85) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.85 - 1);
formula p_human2_maxRetry_collect_samples_row04 = 2 * (1 - 0.97) / (1 + 1 / pow(e, human2_retry * 1)) + (2 * 0.97 - 1);
formula p_drone1_maxRetry_collect_images_row03 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone2_maxRetry_collect_thermal_row01 = 2 * (1 - 0.9) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.9 - 1);
formula p_drone2_maxRetry_collect_thermal_row03 = 2 * (1 - 0.9) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.9 - 1);

const int human1_final = 1;
const int human1_fail = 2;
const int human2_final = 1;
const int human2_fail = 2;
const int drone1_final = 1;
const int drone1_fail = 2;
const int drone2_final = 2;
const int drone2_fail = 3;

module human1_plan
  human1 : [0..human1_fail] init 0;
  human1_retry : [0..3] init 0;
  [human1_0] human1=0 & human1_retry < human1_maxRetry_collect_samples_row02 -> p_human1_maxRetry_collect_samples_row02 : (human1'=1) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row02) : (human1_retry'=human1_retry+1);
  [human1_0] human1=0 & human1_retry >= human1_maxRetry_collect_samples_row02 -> p_human1_maxRetry_collect_samples_row02 : (human1'=1) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row02) : (human1'=human1_fail) & (human1_retry'=0);
  [] human1>=human1_final -> 1 : true;
endmodule

module human2_plan
  human2 : [0..human2_fail] init 0;
  human2_retry : [0..3] init 0;
  [human2_0] human2=0 & human2_retry < human2_maxRetry_collect_samples_row04 -> p_human2_maxRetry_collect_samples_row04 : (human2'=1) & (human2_retry'=0) + (1 - p_human2_maxRetry_collect_samples_row04) : (human2_retry'=human2_retry+1);
  [human2_0] human2=0 & human2_retry >= human2_maxRetry_collect_samples_row04 -> p_human2_maxRetry_collect_samples_row04 : (human2'=1) & (human2_retry'=0) + (1 - p_human2_maxRetry_collect_samples_row04) : (human2'=human2_fail) & (human2_retry'=0);
  [] human2>=human2_final -> 1 : true;
endmodule

module drone1_plan
  drone1 : [0..drone1_fail] init 0;
  drone1_retry : [0..2] init 0;
  [drone1_0] drone1=0 & drone1_retry < drone1_maxRetry_collect_images_row03 -> p_drone1_maxRetry_collect_images_row03 : (drone1'=1) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row03) : (drone1_retry'=drone1_retry+1);
  [drone1_0] drone1=0 & drone1_retry >= drone1_maxRetry_collect_images_row03 -> p_drone1_maxRetry_collect_images_row03 : (drone1'=1) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row03) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [] drone1>=drone1_final -> 1 : true;
endmodule

module drone2_plan
  drone2 : [0..drone2_fail] init 0;
  drone2_retry : [0..2] init 0;
  [drone2_0] drone2=0 & drone2_retry < drone2_maxRetry_collect_thermal_row01 -> p_drone2_maxRetry_collect_thermal_row01 : (drone2'=1) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row01) : (drone2_retry'=drone2_retry+1);
  [drone2_0] drone2=0 & drone2_retry >= drone2_maxRetry_collect_thermal_row01 -> p_drone2_maxRetry_collect_thermal_row01 : (drone2'=1) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row01) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_1] drone2=1 & drone2_retry < drone2_maxRetry_collect_thermal_row03 -> p_drone2_maxRetry_collect_thermal_row03 : (drone2'=2) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row03) : (drone2_retry'=drone2_retry+1);
  [drone2_1] drone2=1 & drone2_retry >= drone2_maxRetry_collect_thermal_row03 -> p_drone2_maxRetry_collect_thermal_row03 : (drone2'=2) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_thermal_row03) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [] drone2>=drone2_final -> 1 : true;
endmodule

rewards "time"
  [human1_0] true : 1.920378;
  [human2_0] true : 2.159891;
  [drone1_0] true : 0.799535;
  [drone2_0] true : 1.000786;
  [drone2_1] true : 1.001219;
endrewards

rewards "fatigue"
  [human1_0] true : 0.240047;
  [human2_0] true : 0.239988;
endrewards
