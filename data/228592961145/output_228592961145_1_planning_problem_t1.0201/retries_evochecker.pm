dtmc

evolve int human1_maxRetry_collect_samples_row01 [0..2];
evolve int human1_maxRetry_collect_samples_row02 [0..3];
evolve int drone2_maxRetry_collect_images_row06 [0..2];
evolve int drone2_maxRetry_collect_images_row04 [0..2];
evolve int drone2_maxRetry_collect_images_row03 [0..2];
evolve int drone2_maxRetry_collect_images_row01 [0..2];

const double e = 2.718281828459045;
formula p_human1_maxRetry_collect_samples_row01 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_human1_maxRetry_collect_samples_row02 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_drone2_maxRetry_collect_images_row06 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.92 - 1);
formula p_drone2_maxRetry_collect_images_row04 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.92 - 1);
formula p_drone2_maxRetry_collect_images_row03 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.92 - 1);
formula p_drone2_maxRetry_collect_images_row01 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.92 - 1);

const int human1_final = 3;
const int human1_fail = 4;
const int drone2_final = 10;
const int drone2_fail = 11;

module human1_plan
  human1 : [0..human1_fail] init 0;
  human1_retry : [0..3] init 0;
  [human1_0] human1=0 & human1_retry < human1_maxRetry_collect_samples_row01 -> p_human1_maxRetry_collect_samples_row01 : (human1'=1) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row01) : (human1_retry'=human1_retry+1);
  [human1_0] human1=0 & human1_retry >= human1_maxRetry_collect_samples_row01 -> p_human1_maxRetry_collect_samples_row01 : (human1'=1) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row01) : (human1'=human1_fail) & (human1_retry'=0);
  [human1_1] human1=1 -> 1 : (human1'=2);
  [human1_2] human1=2 & human1_retry < human1_maxRetry_collect_samples_row02 -> p_human1_maxRetry_collect_samples_row02 : (human1'=3) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row02) : (human1_retry'=human1_retry+1);
  [human1_2] human1=2 & human1_retry >= human1_maxRetry_collect_samples_row02 -> p_human1_maxRetry_collect_samples_row02 : (human1'=3) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row02) : (human1'=human1_fail) & (human1_retry'=0);
  [] human1>=human1_final -> 1 : true;
endmodule

module drone2_plan
  drone2 : [0..drone2_fail] init 0;
  drone2_retry : [0..2] init 0;
  [drone2_0] drone2=0 -> 1 : (drone2'=1);
  [drone2_1] drone2=1 & drone2_retry < drone2_maxRetry_collect_images_row06 -> p_drone2_maxRetry_collect_images_row06 : (drone2'=2) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row06) : (drone2_retry'=drone2_retry+1);
  [drone2_1] drone2=1 & drone2_retry >= drone2_maxRetry_collect_images_row06 -> p_drone2_maxRetry_collect_images_row06 : (drone2'=2) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row06) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_2] drone2=2 -> 1 : (drone2'=3);
  [drone2_3] drone2=3 -> 1 : (drone2'=4);
  [drone2_4] drone2=4 & drone2_retry < drone2_maxRetry_collect_images_row04 -> p_drone2_maxRetry_collect_images_row04 : (drone2'=5) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row04) : (drone2_retry'=drone2_retry+1);
  [drone2_4] drone2=4 & drone2_retry >= drone2_maxRetry_collect_images_row04 -> p_drone2_maxRetry_collect_images_row04 : (drone2'=5) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row04) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_5] drone2=5 -> 1 : (drone2'=6);
  [drone2_6] drone2=6 & drone2_retry < drone2_maxRetry_collect_images_row03 -> p_drone2_maxRetry_collect_images_row03 : (drone2'=7) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row03) : (drone2_retry'=drone2_retry+1);
  [drone2_6] drone2=6 & drone2_retry >= drone2_maxRetry_collect_images_row03 -> p_drone2_maxRetry_collect_images_row03 : (drone2'=7) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row03) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_7] drone2=7 -> 1 : (drone2'=8);
  [drone2_8] drone2=8 -> 1 : (drone2'=9);
  [drone2_9] drone2=9 & drone2_retry < drone2_maxRetry_collect_images_row01 -> p_drone2_maxRetry_collect_images_row01 : (drone2'=10) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row01) : (drone2_retry'=drone2_retry+1);
  [drone2_9] drone2=9 & drone2_retry >= drone2_maxRetry_collect_images_row01 -> p_drone2_maxRetry_collect_images_row01 : (drone2'=10) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row01) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [] drone2>=drone2_final -> 1 : true;
endmodule

rewards "time"
  [human1_0] true : 2.457394;
  [human1_1] true : 0.372877;
  [human1_2] true : 2.449111;
  [drone2_0] true : 0.024723;
  [drone2_1] true : 1.003188;
  [drone2_2] true : 0.021516;
  [drone2_3] true : 0.021061;
  [drone2_4] true : 1.016073;
  [drone2_5] true : 0.022361;
  [drone2_6] true : 1.008422;
  [drone2_7] true : 0.021591;
  [drone2_8] true : 0.021337;
  [drone2_9] true : 1.02289;
endrewards

rewards "fatigue"
  [human1_0] true : 0.307174;
  [human1_2] true : 0.306139;
endrewards
