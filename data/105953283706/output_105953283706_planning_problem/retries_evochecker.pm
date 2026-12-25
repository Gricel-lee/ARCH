dtmc

evolve int human1_maxRetry_harvest_row01 [0..3];
evolve int human1_maxRetry_deliver_to_handover_point_row01 [0..3];
evolve int human1_maxRetry_harvest_row03 [0..3];
evolve int human1_maxRetry_deliver_to_handover_point_row03 [0..3];
evolve int human2_maxRetry_harvest_row02 [0..3];
evolve int human2_maxRetry_deliver_to_handover_point_row02 [0..3];
evolve int human2_maxRetry_harvest_row04 [0..3];
evolve int human2_maxRetry_deliver_to_handover_point_row04 [0..3];
evolve int drone1_maxRetry_drone_pick_n_deliver_1 [0..2];
evolve int drone1_maxRetry_drone_pick_n_deliver_6 [0..2];
evolve int drone1_maxRetry_drone_pick_n_deliver_7 [0..2];
evolve int drone2_maxRetry_drone_pick_n_deliver_2 [0..2];
evolve int drone2_maxRetry_drone_pick_n_deliver_3 [0..2];
evolve int drone2_maxRetry_drone_pick_n_deliver_4 [0..2];
evolve int drone2_maxRetry_drone_pick_n_deliver_5 [0..2];
evolve int drone2_maxRetry_drone_pick_n_deliver_8 [0..2];
evolve int tractor1_maxRetry_final_delivery [0..1];

const double e = 2.718281828459045;
formula p_human1_maxRetry_harvest_row01 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_human1_maxRetry_deliver_to_handover_point_row01 = 2 * (1 - 0.99) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.99 - 1);
formula p_human1_maxRetry_harvest_row03 = 2 * (1 - 0.98) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.98 - 1);
formula p_human1_maxRetry_deliver_to_handover_point_row03 = 2 * (1 - 0.99) / (1 + 1 / pow(e, human1_retry * 1)) + (2 * 0.99 - 1);
formula p_human2_maxRetry_harvest_row02 = 2 * (1 - 0.97) / (1 + 1 / pow(e, human2_retry * 1)) + (2 * 0.97 - 1);
formula p_human2_maxRetry_deliver_to_handover_point_row02 = 2 * (1 - 0.99) / (1 + 1 / pow(e, human2_retry * 1)) + (2 * 0.99 - 1);
formula p_human2_maxRetry_harvest_row04 = 2 * (1 - 0.97) / (1 + 1 / pow(e, human2_retry * 1)) + (2 * 0.97 - 1);
formula p_human2_maxRetry_deliver_to_handover_point_row04 = 2 * (1 - 0.99) / (1 + 1 / pow(e, human2_retry * 1)) + (2 * 0.99 - 1);
formula p_drone1_maxRetry_drone_pick_n_deliver_1 = 2 * (1 - 0.95) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.95 - 1);
formula p_drone1_maxRetry_drone_pick_n_deliver_6 = 2 * (1 - 0.95) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.95 - 1);
formula p_drone1_maxRetry_drone_pick_n_deliver_7 = 2 * (1 - 0.95) / (1 + 1 / pow(e, drone1_retry * 1)) + (2 * 0.95 - 1);
formula p_drone2_maxRetry_drone_pick_n_deliver_2 = 2 * (1 - 0.95) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.95 - 1);
formula p_drone2_maxRetry_drone_pick_n_deliver_3 = 2 * (1 - 0.95) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.95 - 1);
formula p_drone2_maxRetry_drone_pick_n_deliver_4 = 2 * (1 - 0.95) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.95 - 1);
formula p_drone2_maxRetry_drone_pick_n_deliver_5 = 2 * (1 - 0.95) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.95 - 1);
formula p_drone2_maxRetry_drone_pick_n_deliver_8 = 2 * (1 - 0.95) / (1 + 1 / pow(e, drone2_retry * 1)) + (2 * 0.95 - 1);
formula p_tractor1_maxRetry_final_delivery = 2 * (1 - 0.99) / (1 + 1 / pow(e, tractor1_retry * 1)) + (2 * 0.99 - 1);

const int human1_final = 7;
const int human1_fail = 8;
const int human2_final = 7;
const int human2_fail = 8;
const int drone1_final = 5;
const int drone1_fail = 6;
const int drone2_final = 9;
const int drone2_fail = 10;
const int tractor1_final = 1;
const int tractor1_fail = 2;

module human1_plan
  human1 : [0..human1_fail] init 0;
  human1_retry : [0..3] init 0;
  [human1_0] human1=0 -> 1 : (human1'=1);
  [human1_1] human1=1 & human1_retry < human1_maxRetry_harvest_row01 -> p_human1_maxRetry_harvest_row01 : (human1'=2) & (human1_retry'=0) + (1 - p_human1_maxRetry_harvest_row01) : (human1_retry'=human1_retry+1);
  [human1_1] human1=1 & human1_retry >= human1_maxRetry_harvest_row01 -> p_human1_maxRetry_harvest_row01 : (human1'=2) & (human1_retry'=0) + (1 - p_human1_maxRetry_harvest_row01) : (human1'=human1_fail) & (human1_retry'=0);
  [human1_2] human1=2 & human1_retry < human1_maxRetry_deliver_to_handover_point_row01 -> p_human1_maxRetry_deliver_to_handover_point_row01 : (human1'=3) & (human1_retry'=0) + (1 - p_human1_maxRetry_deliver_to_handover_point_row01) : (human1_retry'=human1_retry+1);
  [human1_2] human1=2 & human1_retry >= human1_maxRetry_deliver_to_handover_point_row01 -> p_human1_maxRetry_deliver_to_handover_point_row01 : (human1'=3) & (human1_retry'=0) + (1 - p_human1_maxRetry_deliver_to_handover_point_row01) : (human1'=human1_fail) & (human1_retry'=0);
  [human1_3] human1=3 -> 1 : (human1'=4);
  [human1_4] human1=4 -> 1 : (human1'=5);
  [human1_5] human1=5 & human1_retry < human1_maxRetry_harvest_row03 -> p_human1_maxRetry_harvest_row03 : (human1'=6) & (human1_retry'=0) + (1 - p_human1_maxRetry_harvest_row03) : (human1_retry'=human1_retry+1);
  [human1_5] human1=5 & human1_retry >= human1_maxRetry_harvest_row03 -> p_human1_maxRetry_harvest_row03 : (human1'=6) & (human1_retry'=0) + (1 - p_human1_maxRetry_harvest_row03) : (human1'=human1_fail) & (human1_retry'=0);
  [human1_6] human1=6 & human1_retry < human1_maxRetry_deliver_to_handover_point_row03 -> p_human1_maxRetry_deliver_to_handover_point_row03 : (human1'=7) & (human1_retry'=0) + (1 - p_human1_maxRetry_deliver_to_handover_point_row03) : (human1_retry'=human1_retry+1);
  [human1_6] human1=6 & human1_retry >= human1_maxRetry_deliver_to_handover_point_row03 -> p_human1_maxRetry_deliver_to_handover_point_row03 : (human1'=7) & (human1_retry'=0) + (1 - p_human1_maxRetry_deliver_to_handover_point_row03) : (human1'=human1_fail) & (human1_retry'=0);
  [] human1>=human1_final -> 1 : true;
endmodule

module human2_plan
  human2 : [0..human2_fail] init 0;
  human2_retry : [0..3] init 0;
  [human2_0] human2=0 -> 1 : (human2'=1);
  [human2_1] human2=1 -> 1 : (human2'=2);
  [human2_2] human2=2 & human2_retry < human2_maxRetry_harvest_row02 -> p_human2_maxRetry_harvest_row02 : (human2'=3) & (human2_retry'=0) + (1 - p_human2_maxRetry_harvest_row02) : (human2_retry'=human2_retry+1);
  [human2_2] human2=2 & human2_retry >= human2_maxRetry_harvest_row02 -> p_human2_maxRetry_harvest_row02 : (human2'=3) & (human2_retry'=0) + (1 - p_human2_maxRetry_harvest_row02) : (human2'=human2_fail) & (human2_retry'=0);
  [human2_3] human2=3 & human2_retry < human2_maxRetry_deliver_to_handover_point_row02 -> p_human2_maxRetry_deliver_to_handover_point_row02 : (human2'=4) & (human2_retry'=0) + (1 - p_human2_maxRetry_deliver_to_handover_point_row02) : (human2_retry'=human2_retry+1);
  [human2_3] human2=3 & human2_retry >= human2_maxRetry_deliver_to_handover_point_row02 -> p_human2_maxRetry_deliver_to_handover_point_row02 : (human2'=4) & (human2_retry'=0) + (1 - p_human2_maxRetry_deliver_to_handover_point_row02) : (human2'=human2_fail) & (human2_retry'=0);
  [human2_4] human2=4 -> 1 : (human2'=5);
  [human2_5] human2=5 & human2_retry < human2_maxRetry_harvest_row04 -> p_human2_maxRetry_harvest_row04 : (human2'=6) & (human2_retry'=0) + (1 - p_human2_maxRetry_harvest_row04) : (human2_retry'=human2_retry+1);
  [human2_5] human2=5 & human2_retry >= human2_maxRetry_harvest_row04 -> p_human2_maxRetry_harvest_row04 : (human2'=6) & (human2_retry'=0) + (1 - p_human2_maxRetry_harvest_row04) : (human2'=human2_fail) & (human2_retry'=0);
  [human2_6] human2=6 & human2_retry < human2_maxRetry_deliver_to_handover_point_row04 -> p_human2_maxRetry_deliver_to_handover_point_row04 : (human2'=7) & (human2_retry'=0) + (1 - p_human2_maxRetry_deliver_to_handover_point_row04) : (human2_retry'=human2_retry+1);
  [human2_6] human2=6 & human2_retry >= human2_maxRetry_deliver_to_handover_point_row04 -> p_human2_maxRetry_deliver_to_handover_point_row04 : (human2'=7) & (human2_retry'=0) + (1 - p_human2_maxRetry_deliver_to_handover_point_row04) : (human2'=human2_fail) & (human2_retry'=0);
  [] human2>=human2_final -> 1 : true;
endmodule

module drone1_plan
  drone1 : [0..drone1_fail] init 0;
  drone1_retry : [0..2] init 0;
  [drone1_0] drone1=0 & drone1_retry < drone1_maxRetry_drone_pick_n_deliver_1 -> p_drone1_maxRetry_drone_pick_n_deliver_1 : (drone1'=1) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_drone_pick_n_deliver_1) : (drone1_retry'=drone1_retry+1);
  [drone1_0] drone1=0 & drone1_retry >= drone1_maxRetry_drone_pick_n_deliver_1 -> p_drone1_maxRetry_drone_pick_n_deliver_1 : (drone1'=1) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_drone_pick_n_deliver_1) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_1] drone1=1 -> 1 : (drone1'=2);
  [drone1_2] drone1=2 & drone1_retry < drone1_maxRetry_drone_pick_n_deliver_6 -> p_drone1_maxRetry_drone_pick_n_deliver_6 : (drone1'=3) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_drone_pick_n_deliver_6) : (drone1_retry'=drone1_retry+1);
  [drone1_2] drone1=2 & drone1_retry >= drone1_maxRetry_drone_pick_n_deliver_6 -> p_drone1_maxRetry_drone_pick_n_deliver_6 : (drone1'=3) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_drone_pick_n_deliver_6) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [drone1_3] drone1=3 -> 1 : (drone1'=4);
  [drone1_4] drone1=4 & drone1_retry < drone1_maxRetry_drone_pick_n_deliver_7 -> p_drone1_maxRetry_drone_pick_n_deliver_7 : (drone1'=5) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_drone_pick_n_deliver_7) : (drone1_retry'=drone1_retry+1);
  [drone1_4] drone1=4 & drone1_retry >= drone1_maxRetry_drone_pick_n_deliver_7 -> p_drone1_maxRetry_drone_pick_n_deliver_7 : (drone1'=5) & (drone1_retry'=0) + (1 - p_drone1_maxRetry_drone_pick_n_deliver_7) : (drone1'=drone1_fail) & (drone1_retry'=0);
  [] drone1>=drone1_final -> 1 : true;
endmodule

module drone2_plan
  drone2 : [0..drone2_fail] init 0;
  drone2_retry : [0..2] init 0;
  [drone2_0] drone2=0 & drone2_retry < drone2_maxRetry_drone_pick_n_deliver_2 -> p_drone2_maxRetry_drone_pick_n_deliver_2 : (drone2'=1) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_drone_pick_n_deliver_2) : (drone2_retry'=drone2_retry+1);
  [drone2_0] drone2=0 & drone2_retry >= drone2_maxRetry_drone_pick_n_deliver_2 -> p_drone2_maxRetry_drone_pick_n_deliver_2 : (drone2'=1) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_drone_pick_n_deliver_2) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_1] drone2=1 -> 1 : (drone2'=2);
  [drone2_2] drone2=2 & drone2_retry < drone2_maxRetry_drone_pick_n_deliver_3 -> p_drone2_maxRetry_drone_pick_n_deliver_3 : (drone2'=3) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_drone_pick_n_deliver_3) : (drone2_retry'=drone2_retry+1);
  [drone2_2] drone2=2 & drone2_retry >= drone2_maxRetry_drone_pick_n_deliver_3 -> p_drone2_maxRetry_drone_pick_n_deliver_3 : (drone2'=3) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_drone_pick_n_deliver_3) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_3] drone2=3 -> 1 : (drone2'=4);
  [drone2_4] drone2=4 & drone2_retry < drone2_maxRetry_drone_pick_n_deliver_4 -> p_drone2_maxRetry_drone_pick_n_deliver_4 : (drone2'=5) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_drone_pick_n_deliver_4) : (drone2_retry'=drone2_retry+1);
  [drone2_4] drone2=4 & drone2_retry >= drone2_maxRetry_drone_pick_n_deliver_4 -> p_drone2_maxRetry_drone_pick_n_deliver_4 : (drone2'=5) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_drone_pick_n_deliver_4) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_5] drone2=5 -> 1 : (drone2'=6);
  [drone2_6] drone2=6 & drone2_retry < drone2_maxRetry_drone_pick_n_deliver_5 -> p_drone2_maxRetry_drone_pick_n_deliver_5 : (drone2'=7) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_drone_pick_n_deliver_5) : (drone2_retry'=drone2_retry+1);
  [drone2_6] drone2=6 & drone2_retry >= drone2_maxRetry_drone_pick_n_deliver_5 -> p_drone2_maxRetry_drone_pick_n_deliver_5 : (drone2'=7) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_drone_pick_n_deliver_5) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [drone2_7] drone2=7 -> 1 : (drone2'=8);
  [drone2_8] drone2=8 & drone2_retry < drone2_maxRetry_drone_pick_n_deliver_8 -> p_drone2_maxRetry_drone_pick_n_deliver_8 : (drone2'=9) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_drone_pick_n_deliver_8) : (drone2_retry'=drone2_retry+1);
  [drone2_8] drone2=8 & drone2_retry >= drone2_maxRetry_drone_pick_n_deliver_8 -> p_drone2_maxRetry_drone_pick_n_deliver_8 : (drone2'=9) & (drone2_retry'=0) + (1 - p_drone2_maxRetry_drone_pick_n_deliver_8) : (drone2'=drone2_fail) & (drone2_retry'=0);
  [] drone2>=drone2_final -> 1 : true;
endmodule

module tractor1_plan
  tractor1 : [0..tractor1_fail] init 0;
  tractor1_retry : [0..1] init 0;
  [tractor1_0] tractor1=0 & tractor1_retry < tractor1_maxRetry_final_delivery -> p_tractor1_maxRetry_final_delivery : (tractor1'=1) & (tractor1_retry'=0) + (1 - p_tractor1_maxRetry_final_delivery) : (tractor1_retry'=tractor1_retry+1);
  [tractor1_0] tractor1=0 & tractor1_retry >= tractor1_maxRetry_final_delivery -> p_tractor1_maxRetry_final_delivery : (tractor1'=1) & (tractor1_retry'=0) + (1 - p_tractor1_maxRetry_final_delivery) : (tractor1'=tractor1_fail) & (tractor1_retry'=0);
  [] tractor1>=tractor1_final -> 1 : true;
endmodule

rewards "time"
  [human1_0] true : 0.507266;
  [human1_1] true : 1.476396;
  [human1_2] true : 0.680137;
  [human1_3] true : 0.232494;
  [human1_4] true : 0.099381;
  [human1_5] true : 1.473667;
  [human1_6] true : 0.390983;
  [human2_0] true : 0.528092;
  [human2_1] true : 0.3318;
  [human2_2] true : 1.696191;
  [human2_3] true : 0.594484;
  [human2_4] true : 0.255744;
  [human2_5] true : 1.706138;
  [human2_6] true : 0.300688;
  [drone1_0] true : 0.184504;
  [drone1_1] true : 0.146432;
  [drone1_2] true : 0.184504;
  [drone1_3] true : 0.146432;
  [drone1_4] true : 0.184504;
  [drone2_0] true : 0.184504;
  [drone2_1] true : 0.146432;
  [drone2_2] true : 0.184504;
  [drone2_3] true : 0.146432;
  [drone2_4] true : 0.184504;
  [drone2_5] true : 0.146432;
  [drone2_6] true : 0.184504;
  [drone2_7] true : 0.146432;
  [drone2_8] true : 0.184504;
  [tractor1_0] true : 0.183168;
endrewards

rewards "fatigue"
  [human1_1] true : 0.738198;
  [human1_2] true : 0.719722;
  [human1_5] true : 0.736833;
  [human1_6] true : 0.413738;
  [human2_2] true : 0.726939;
  [human2_3] true : 0.571619;
  [human2_5] true : 0.731202;
  [human2_6] true : 0.289123;
endrewards
