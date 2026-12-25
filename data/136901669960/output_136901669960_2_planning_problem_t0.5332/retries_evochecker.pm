dtmc

evolve int drone1_maxRetry_collect_images_row02 [0..2];
evolve int drone1_maxRetry_collect_images_row03 [0..2];
evolve int drone2_maxRetry_collect_images_row05 [0..2];
evolve int drone2_maxRetry_collect_images_row06 [0..2];

const double e = 2.718281828459045;
formula p_drone1_maxRetry_collect_images_row02 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone1_maxRetry_collect_images_row03 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone2_maxRetry_collect_images_row05 = 2 * (1 - 0.85) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.85 - 1);
formula p_drone2_maxRetry_collect_images_row06 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.92 - 1);

const int drone1_final = 2;
const int drone1_fail = 3;
const int drone2_final = 2;
const int drone2_fail = 3;

module drone1_plan
  drone1 : [0..drone1_fail] init 0;
  drone1_retry : [0..2] init 0;
  [drone1_0] drone1=0 & drone1_retry < drone1_maxRetry_collect_images_row02 -> p_drone1_maxRetry_collect_images_row02 : (drone1'=1) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row02) : (drone1_retry'=drone1_retry+1);
  [drone1_0] drone1=0 & drone1_retry >= drone1_maxRetry_collect_images_row02 -> p_drone1_maxRetry_collect_images_row02 : (drone1'=1) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row02) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_1] drone1=1 & drone1_retry < drone1_maxRetry_collect_images_row03 -> p_drone1_maxRetry_collect_images_row03 : (drone1'=2) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row03) : (drone1_retry'=drone1_retry+1);
  [drone1_1] drone1=1 & drone1_retry >= drone1_maxRetry_collect_images_row03 -> p_drone1_maxRetry_collect_images_row03 : (drone1'=2) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row03) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [] drone1>=drone1_final -> 1 : true;
endmodule

module drone2_plan
  drone2 : [0..drone2_fail] init 0;
  drone2_retry : [0..2] init 0;
  [drone2_0] drone2=0 & drone2_retry < drone2_maxRetry_collect_images_row05 -> p_drone2_maxRetry_collect_images_row05 : (drone2'=1) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row05) : (drone2_retry'=drone2_retry+1);
  [drone2_0] drone2=0 & drone2_retry >= drone2_maxRetry_collect_images_row05 -> p_drone2_maxRetry_collect_images_row05 : (drone2'=1) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row05) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_1] drone2=1 & drone2_retry < drone2_maxRetry_collect_images_row06 -> p_drone2_maxRetry_collect_images_row06 : (drone2'=2) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row06) : (drone2_retry'=drone2_retry+1);
  [drone2_1] drone2=1 & drone2_retry >= drone2_maxRetry_collect_images_row06 -> p_drone2_maxRetry_collect_images_row06 : (drone2'=2) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row06) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [] drone2>=drone2_final -> 1 : true;
endmodule

rewards "time"
  [drone1_0] true : 1.019442;
  [drone1_1] true : 1.008422;
  [drone2_0] true : 1.011341;
  [drone2_1] true : 1.003188;
endrewards

rewards "fatigue"
endrewards
