dtmc

evolve int human1_maxRetry_collect_images_row05 [0..3];
evolve int human1_maxRetry_collect_images_row06 [0..3];
evolve int human2_maxRetry_collect_images_row02 [0..3];
evolve int human2_maxRetry_collect_images_row03 [0..3];

const double e = 2.718281828459045;
formula p_human1_maxRetry_collect_images_row05 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_human1_maxRetry_collect_images_row06 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_human2_maxRetry_collect_images_row02 = 2 * (1 - 0.97) / (1 + 1 / pow(e, human2_retry * 1)) + (2 * 0.97 - 1);
formula p_human2_maxRetry_collect_images_row03 = 2 * (1 - 0.97) / (1 + 1 / pow(e, human2_retry * 1)) + (2 * 0.97 - 1);

const int human1_final = 8;
const int human1_fail = 9;
const int human2_final = 5;
const int human2_fail = 6;

module human1_plan
  human1 : [0..human1_fail] init 0;
  human1_retry : [0..3] init 0;
  [human1_0] human1=0 -> 1 : (human1'=1);
  [human1_1] human1=1 -> 1 : (human1'=2);
  [human1_2] human1=2 -> 1 : (human1'=3);
  [human1_3] human1=3 -> 1 : (human1'=4);
  [human1_4] human1=4 -> 1 : (human1'=5);
  [human1_5] human1=5 & human1_retry < human1_maxRetry_collect_images_row05 -> p_human1_maxRetry_collect_images_row05 : (human1'=6) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_images_row05) : (human1_retry'=human1_retry+1);
  [human1_5] human1=5 & human1_retry >= human1_maxRetry_collect_images_row05 -> p_human1_maxRetry_collect_images_row05 : (human1'=6) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_images_row05) : (human1'=human1_fail) & (human1_retry'=0);
  [human1_6] human1=6 -> 1 : (human1'=7);
  [human1_7] human1=7 & human1_retry < human1_maxRetry_collect_images_row06 -> p_human1_maxRetry_collect_images_row06 : (human1'=8) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_images_row06) : (human1_retry'=human1_retry+1);
  [human1_7] human1=7 & human1_retry >= human1_maxRetry_collect_images_row06 -> p_human1_maxRetry_collect_images_row06 : (human1'=8) & (human1_retry'=0) + (1 - p_human1_maxRetry_collect_images_row06) : (human1'=human1_fail) & (human1_retry'=0);
  [] human1>=human1_final -> 1 : true;
endmodule

module human2_plan
  human2 : [0..human2_fail] init 0;
  human2_retry : [0..3] init 0;
  [human2_0] human2=0 -> 1 : (human2'=1);
  [human2_1] human2=1 -> 1 : (human2'=2);
  [human2_2] human2=2 & human2_retry < human2_maxRetry_collect_images_row02 -> p_human2_maxRetry_collect_images_row02 : (human2'=3) & (human2_retry'=0) + (1 - p_human2_maxRetry_collect_images_row02) : (human2_retry'=human2_retry+1);
  [human2_2] human2=2 & human2_retry >= human2_maxRetry_collect_images_row02 -> p_human2_maxRetry_collect_images_row02 : (human2'=3) & (human2_retry'=0) + (1 - p_human2_maxRetry_collect_images_row02) : (human2'=human2_fail) & (human2_retry'=0);
  [human2_3] human2=3 -> 1 : (human2'=4);
  [human2_4] human2=4 & human2_retry < human2_maxRetry_collect_images_row03 -> p_human2_maxRetry_collect_images_row03 : (human2'=5) & (human2_retry'=0) + (1 - p_human2_maxRetry_collect_images_row03) : (human2_retry'=human2_retry+1);
  [human2_4] human2=4 & human2_retry >= human2_maxRetry_collect_images_row03 -> p_human2_maxRetry_collect_images_row03 : (human2'=5) & (human2_retry'=0) + (1 - p_human2_maxRetry_collect_images_row03) : (human2'=human2_fail) & (human2_retry'=0);
  [] human2>=human2_final -> 1 : true;
endmodule

rewards "time"
  [human1_0] true : 0.219202;
  [human1_1] true : 0.319985;
  [human1_2] true : 0.342139;
  [human1_3] true : 0.557093;
  [human1_4] true : 0.293731;
  [human1_5] true : 1.822236;
  [human1_6] true : 0.548376;
  [human1_7] true : 1.807547;
  [human2_0] true : 0.233222;
  [human2_1] true : 0.329683;
  [human2_2] true : 2.142972;
  [human2_3] true : 0.565106;
  [human2_4] true : 2.119806;
endrewards

rewards "fatigue"
  [human1_5] true : 0.303706;
  [human1_7] true : 0.301258;
  [human2_2] true : 0.306139;
  [human2_4] true : 0.302829;
endrewards
