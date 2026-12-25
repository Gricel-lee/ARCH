dtmc

evolve int human1_maxRetry_collect_samples_row01 [0..3];
evolve int human1_maxRetry_collect_samples_row02 [0..3];
evolve int drone1_maxRetry_collect_images_row02 [0..2];
evolve int drone1_maxRetry_collect_images_row04 [0..2];
evolve int drone1_maxRetry_collect_images_row03 [0..2];
evolve int drone1_maxRetry_collect_images_row01 [0..2];
evolve int drone2_maxRetry_collect_images_row05 [0..2];
evolve int drone2_maxRetry_collect_images_row06 [0..2];

const double e = 2.718281828459045;
formula p_human1_maxRetry_collect_samples_row01 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_human1_maxRetry_collect_samples_row02 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_drone1_maxRetry_collect_images_row02 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone1_maxRetry_collect_images_row04 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone1_maxRetry_collect_images_row03 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone1_maxRetry_collect_images_row01 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.92 - 1);
formula p_drone2_maxRetry_collect_images_row05 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.92 - 1);
formula p_drone2_maxRetry_collect_images_row06 = 2 * (1 - 0.92) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.92 - 1);

const int human1_final = 4;
const int human1_fail = 5;
const int drone1_final = 11;
const int drone1_fail = 12;
const int drone2_final = 5;
const int drone2_fail = 6;

module human1_plan
  human1 : [0..human1_fail] init 0;
  human1_retry : [0..3] init 0;
  [human1_0] human1=0 -> 1 : (human1'=1);
  [human1_1] human1=1 & human1_retry < human1_maxRetry_collect_samples_row01 -> p_human1_maxRetry_collect_samples_row01 : (human1'=2) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row01) : (human1_retry'=human1_retry+1);
  [human1_1] human1=1 & human1_retry >= human1_maxRetry_collect_samples_row01 -> p_human1_maxRetry_collect_samples_row01 : (human1'=2) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row01) : (human1'=human1_fail) & (human1_retry'=0);
  [human1_2] human1=2 -> 1 : (human1'=3);
  [human1_3] human1=3 & human1_retry < human1_maxRetry_collect_samples_row02 -> p_human1_maxRetry_collect_samples_row02 : (human1'=4) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row02) : (human1_retry'=human1_retry+1);
  [human1_3] human1=3 & human1_retry >= human1_maxRetry_collect_samples_row02 -> p_human1_maxRetry_collect_samples_row02 : (human1'=4) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_samples_row02) : (human1'=human1_fail) & (human1_retry'=0);
  [] human1>=human1_final -> 1 : true;
endmodule

module drone1_plan
  drone1 : [0..drone1_fail] init 0;
  drone1_retry : [0..2] init 0;
  [drone1_0] drone1=0 -> 1 : (drone1'=1);
  [drone1_1] drone1=1 -> 1 : (drone1'=2);
  [drone1_2] drone1=2 & drone1_retry < drone1_maxRetry_collect_images_row02 -> p_drone1_maxRetry_collect_images_row02 : (drone1'=3) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row02) : (drone1_retry'=drone1_retry+1);
  [drone1_2] drone1=2 & drone1_retry >= drone1_maxRetry_collect_images_row02 -> p_drone1_maxRetry_collect_images_row02 : (drone1'=3) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row02) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_3] drone1=3 -> 1 : (drone1'=4);
  [drone1_4] drone1=4 -> 1 : (drone1'=5);
  [drone1_5] drone1=5 & drone1_retry < drone1_maxRetry_collect_images_row04 -> p_drone1_maxRetry_collect_images_row04 : (drone1'=6) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row04) : (drone1_retry'=drone1_retry+1);
  [drone1_5] drone1=5 & drone1_retry >= drone1_maxRetry_collect_images_row04 -> p_drone1_maxRetry_collect_images_row04 : (drone1'=6) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row04) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_6] drone1=6 -> 1 : (drone1'=7);
  [drone1_7] drone1=7 & drone1_retry < drone1_maxRetry_collect_images_row03 -> p_drone1_maxRetry_collect_images_row03 : (drone1'=8) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row03) : (drone1_retry'=drone1_retry+1);
  [drone1_7] drone1=7 & drone1_retry >= drone1_maxRetry_collect_images_row03 -> p_drone1_maxRetry_collect_images_row03 : (drone1'=8) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row03) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_8] drone1=8 -> 1 : (drone1'=9);
  [drone1_9] drone1=9 -> 1 : (drone1'=10);
  [drone1_10] drone1=10 & drone1_retry < drone1_maxRetry_collect_images_row01 -> p_drone1_maxRetry_collect_images_row01 : (drone1'=11) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row01) : (drone1_retry'=drone1_retry+1);
  [drone1_10] drone1=10 & drone1_retry >= drone1_maxRetry_collect_images_row01 -> p_drone1_maxRetry_collect_images_row01 : (drone1'=11) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_collect_images_row01) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [] drone1>=drone1_final -> 1 : true;
endmodule

module drone2_plan
  drone2 : [0..drone2_fail] init 0;
  drone2_retry : [0..2] init 0;
  [drone2_0] drone2=0 -> 1 : (drone2'=1);
  [drone2_1] drone2=1 -> 1 : (drone2'=2);
  [drone2_2] drone2=2 & drone2_retry < drone2_maxRetry_collect_images_row05 -> p_drone2_maxRetry_collect_images_row05 : (drone2'=3) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row05) : (drone2_retry'=drone2_retry+1);
  [drone2_2] drone2=2 & drone2_retry >= drone2_maxRetry_collect_images_row05 -> p_drone2_maxRetry_collect_images_row05 : (drone2'=3) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row05) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_3] drone2=3 -> 1 : (drone2'=4);
  [drone2_4] drone2=4 & drone2_retry < drone2_maxRetry_collect_images_row06 -> p_drone2_maxRetry_collect_images_row06 : (drone2'=5) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row06) : (drone2_retry'=drone2_retry+1);
  [drone2_4] drone2=4 & drone2_retry >= drone2_maxRetry_collect_images_row06 -> p_drone2_maxRetry_collect_images_row06 : (drone2'=5) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_collect_images_row06) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [] drone2>=drone2_final -> 1 : true;
endmodule

rewards "time"
  [human1_0] true : 0.219202;
  [human1_1] true : 2.457394;
  [human1_2] true : 0.372877;
  [human1_3] true : 2.449111;
  [drone1_0] true : 0.030844;
  [drone1_1] true : 0.021337;
  [drone1_2] true : 1.019442;
  [drone1_3] true : 0.024821;
  [drone1_4] true : 0.022361;
  [drone1_5] true : 1.016073;
  [drone1_6] true : 0.024881;
  [drone1_7] true : 1.008422;
  [drone1_8] true : 0.024821;
  [drone1_9] true : 0.021973;
  [drone1_10] true : 1.02289;
  [drone2_0] true : 0.089629;
  [drone2_1] true : 0.021061;
  [drone2_2] true : 1.011341;
  [drone2_3] true : 0.024723;
  [drone2_4] true : 1.003188;
endrewards

rewards "fatigue"
  [human1_1] true : 0.307174;
  [human1_3] true : 0.306139;
endrewards
