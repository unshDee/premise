# Tests in the merged code: three real cases

The runs behind the table in [Tests in the merged code](../../site/docs.md#tests-in-the-merged-code), 5 December 2026.

Each case is a local clone of the repository with branch `b` at the PR's head and `main` at the base
it merged into (the commits below, as in [`replay-cases/`](replay-cases/)). In the clone:

```
PREMISE_STORE=<empty folder> uv run premise check --from-git --base main --tests "<python> -m pytest"
```

where `<python>` is a virtual environment with that repository's test dependencies. Time is the wall
time `time` printed for the whole command. The full output files were not kept: the lines below are
copied from the record of the session in which the runs were made, with the terminal's line wrapping as
it was. Each block is the start of the part of the output about tests; the output goes on after it.

On 11 December 2026 the selection was run again with the current code, on the same commits, with a test
command that runs nothing and writes the test ids it is given to a file. It selected the same number of
tests in each case: 119, 5 and 98. Those ids are listed under each case. The failures and the times are
from 5 December only; the test environments were not kept, so the tests were not run again.

## inference-perf #629

[kubernetes-sigs/inference-perf #629](https://github.com/kubernetes-sigs/inference-perf/pull/629): branch `92051c2`, base `36d7f2e`. This is the case the replay misses.

- Tests selected: 119
- Failed only in the merged code: `tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_supported_apis_and_metric_metadata`, the test that broke main
- Exit code: 1
- Time: about 16 s (`16.129 total`)

```
✗ 1 test of the 119 that reach both sides' changes fails only in git's merge of 
main into b
  Every call fits. What a function does changed.

tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_supp
orted_apis_and_metric_metadata  
    reaches make_client() in 
tests/required/client/modelserver/backend_client_suite.py, changed on b
    reaches APIConfig() in inference_perf/config/apis/config.py, changed on main
    reaches get_supported_apis() in 
inference_perf/client/modelserver/mock_client.py, changed on main
    reaches get_supported_apis() in 
inference_perf/client/modelserver/vllm_client.py, changed on main
    reaches get_supported_apis() in 
inference_perf/datagen/hf_sharegpt_datagen.py, changed on main
    reaches get_supported_apis() in inference_perf/datagen/mock_datagen.py, 
changed on main
    reaches get_supported_apis() in 
inference_perf/datagen/replay_graph_session_datagen.py, changed on main
```

<details><summary>The 119 selected test ids</summary>

```
e2e/tests/test_sim_killed_midrun.py::test_summary_reports_failures_when_sim_killed_midrun
tests/required/apis/test_anthropic_messages.py::test_anthropic_messages_process_response_uses_anthropic_usage
tests/required/apis/test_anthropic_messages.py::test_anthropic_messages_streaming_preserves_usage_across_events
tests/required/apis/test_anthropic_messages.py::test_session_anthropic_messages_records_tool_use_for_replay
tests/required/apis/test_anthropic_messages.py::test_session_anthropic_messages_streaming_records_tool_use_for_replay
tests/required/apis/test_chat.py::test_count_prompt_tokens_includes_prefix_text
tests/required/apis/test_chat.py::test_count_prompt_tokens_without_prefix_text_unchanged
tests/required/apis/test_streaming_parser.py::test_parse_sse_stream
tests/required/apis/test_streaming_parser.py::test_parse_sse_stream_interrupted_preserves_partial_body
tests/required/apis/test_streaming_parser.py::test_parse_sse_stream_timestamps_only_content_events
tests/required/apis/test_user_session.py::TestUserSessionTruncation::test_prompt_truncation_history
tests/required/apis/test_user_session.py::TestUserSessionTruncation::test_prompt_truncation_system_prompt
tests/required/client/modelserver/test_openai_client.py::test_anthropic_messages_request_uses_messages_route_and_headers
tests/required/client/modelserver/test_openai_client.py::test_otel_records_output_from_sse_response
tests/required/client/modelserver/test_openai_client.py::test_process_request_client_error
tests/required/client/modelserver/test_openai_client.py::test_process_request_general_exception
tests/required/client/modelserver/test_openai_client.py::test_process_request_timeout
tests/required/client/modelserver/test_openai_client.py::test_session_id_header_injected_when_both_set
tests/required/client/modelserver/test_openai_client.py::test_session_id_header_not_injected_when_header_key_is_none
tests/required/client/modelserver/test_openai_client.py::test_session_id_header_not_injected_when_neither_id_is_set
tests/required/client/modelserver/test_openai_client.py::test_session_id_takes_precedence_over_user_session_id
tests/required/client/modelserver/test_openai_client.py::test_user_session_id_used_when_session_id_is_none
tests/required/client/modelserver/test_sglang_client.py::TestSGLangClient::test_http_error_recorded_with_backend_error_body
tests/required/client/modelserver/test_sglang_client.py::TestSGLangClient::test_interrupted_stream_preserves_partial_body
tests/required/client/modelserver/test_sglang_client.py::TestSGLangClient::test_malformed_200_recorded_as_failure
tests/required/client/modelserver/test_sglang_client.py::TestSGLangClient::test_model_name_inferred_from_models_endpoint
tests/required/client/modelserver/test_sglang_client.py::TestSGLangClient::test_non_streaming_chat_parsing
tests/required/client/modelserver/test_sglang_client.py::TestSGLangClient::test_non_streaming_chat_request_serialization
tests/required/client/modelserver/test_sglang_client.py::TestSGLangClient::test_non_streaming_completion_parsing
tests/required/client/modelserver/test_sglang_client.py::TestSGLangClient::test_streaming_chat_parsing
tests/required/client/modelserver/test_sglang_client.py::TestSGLangClient::test_streaming_completion_parsing
tests/required/client/modelserver/test_sglang_client.py::TestSGLangClient::test_streaming_completion_request_serialization
tests/required/client/modelserver/test_sglang_client.py::TestSGLangClient::test_supported_apis_and_metric_metadata
tests/required/client/modelserver/test_tgi_client.py::TestTGIClient::test_http_error_recorded_with_backend_error_body
tests/required/client/modelserver/test_tgi_client.py::TestTGIClient::test_interrupted_stream_preserves_partial_body
tests/required/client/modelserver/test_tgi_client.py::TestTGIClient::test_malformed_200_recorded_as_failure
tests/required/client/modelserver/test_tgi_client.py::TestTGIClient::test_model_name_inferred_from_models_endpoint
tests/required/client/modelserver/test_tgi_client.py::TestTGIClient::test_non_streaming_chat_parsing
tests/required/client/modelserver/test_tgi_client.py::TestTGIClient::test_non_streaming_chat_request_serialization
tests/required/client/modelserver/test_tgi_client.py::TestTGIClient::test_non_streaming_completion_parsing
tests/required/client/modelserver/test_tgi_client.py::TestTGIClient::test_streaming_chat_parsing
tests/required/client/modelserver/test_tgi_client.py::TestTGIClient::test_streaming_completion_parsing
tests/required/client/modelserver/test_tgi_client.py::TestTGIClient::test_streaming_completion_request_serialization
tests/required/client/modelserver/test_tgi_client.py::TestTGIClient::test_supported_apis_and_metric_metadata
tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_http_error_recorded_with_backend_error_body
tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_interrupted_stream_preserves_partial_body
tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_malformed_200_recorded_as_failure
tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_model_name_inferred_from_models_endpoint
tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_non_streaming_chat_parsing
tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_non_streaming_chat_request_serialization
tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_non_streaming_completion_parsing
tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_streaming_chat_parsing
tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_streaming_completion_parsing
tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_streaming_completion_request_serialization
tests/required/client/modelserver/test_vllm_client.py::TestVLLMClient::test_supported_apis_and_metric_metadata
tests/required/datagen/test_datagen_fuzz.py::test_datagen_length_fuzz
tests/required/datagen/test_datagen_fuzz.py::test_shared_prefix_real_tokenizer_small_question_len
tests/required/datagen/test_shared_prefix.py::test_shared_prefix_length_single_turn
tests/required/loadgen/test_multi_turn_hang.py::TestMultiTurnHang::test_worker_simulation_no_hang
tests/required/reportgen/test_error_report.py::TestRequestFailuresByLabel::test_all_success_empty_by_label
tests/required/reportgen/test_error_report.py::TestRequestFailuresByLabel::test_identical_messages_merged_with_session_ids
tests/required/reportgen/test_error_report.py::TestRequestFailuresByLabel::test_labels_sorted_by_descending_count
tests/required/reportgen/test_error_report.py::TestRequestFailuresByLabel::test_messages_capped_by_max_error_messages
tests/required/reportgen/test_error_report.py::TestRequestFailuresByLabel::test_mixed_errors_bucketed
tests/required/reportgen/test_error_report.py::TestRequestFailuresByLabel::test_session_id_attached_to_messages
tests/required/reportgen/test_failure_reporting.py::TestRequestFailuresByLabel::test_all_success_empty_by_label
tests/required/reportgen/test_failure_reporting.py::TestRequestFailuresByLabel::test_identical_messages_merged_with_session_ids
tests/required/reportgen/test_failure_reporting.py::TestRequestFailuresByLabel::test_labels_sorted_by_descending_count
tests/required/reportgen/test_failure_reporting.py::TestRequestFailuresByLabel::test_messages_capped_by_max_error_messages
tests/required/reportgen/test_failure_reporting.py::TestRequestFailuresByLabel::test_mixed_errors_bucketed
tests/required/reportgen/test_failure_reporting.py::TestRequestFailuresByLabel::test_session_id_attached_to_messages
tests/required/reportgen/test_lifecycle_report_shape.py::test_lifecycle_report_shape_populated
tests/required/reportgen/test_lifecycle_report_shape.py::test_lifecycle_report_shape_with_failures
tests/required/reportgen/test_multimodal_metrics.py::test_summarize_requests_multimodal_metrics
tests/required/reportgen/test_summarize_requests.py::test_itl_not_inflated_by_per_chunk_bos
tests/required/reportgen/test_summarize_requests.py::test_output_len_not_recomputed_from_chunks
tests/required/reportgen/test_summarize_requests.py::test_summarize_requests_handles_null_prompt_tokens_details
tests/required/reportgen/test_summarize_requests.py::test_summarize_requests_multiple_tokens_same_timestamp
tests/required/reportgen/test_summarize_requests.py::test_summarize_requests_output_tokens_falls_back_to_client_count
tests/required/reportgen/test_summarize_requests.py::test_summarize_requests_surfaces_output_token_usage
tests/required/reportgen/test_summarize_requests.py::test_summarize_requests_surfaces_prompt_cache_usage
tests/required/reportgen/test_summarize_requests.py::test_summarize_requests_token_mismatch
tests/required/reportgen/test_summarize_requests.py::test_summarize_requests_token_usage_propagates_percentile_keys
tests/required/reportgen/test_summarize_requests.py::test_summarize_requests_tpot_calculation
tests/required/reportgen/test_summarize_requests.py::test_summarize_requests_tpot_fallback
tests/required/reportgen/test_summarize_requests.py::test_summarize_requests_with_chunks
tests/required/reportgen/test_summarize_requests.py::test_use_server_output_tokens_falls_back_without_usage
tests/required/reportgen/test_summarize_requests.py::test_use_server_output_tokens_flag_switches_tpot_ntpot_divisor
tests/required/reportgen/test_summarize_requests.py::test_use_server_output_tokens_switches_goodput_token_total
tests/required/reportgen/test_summarize_requests.py::test_use_server_output_tokens_switches_output_throughput
tests/required/reportgen/test_summarize_requests.py::test_use_server_output_tokens_works_for_non_streaming
tests/test_multitenant_loadgen.py::TestMultiTenantLoadGen::test_client_slo_resolution
tests/test_multitenant_loadgen.py::TestMultiTenantLoadGen::test_client_slo_resolution_malformed_values
tests/test_multitenant_loadgen.py::TestMultiTenantLoadGen::test_mock_server_headers_transmission
tests/test_multitenant_loadgen.py::TestMultiTenantLoadGen::test_mock_server_headers_transmission_casing_overwrite
tests/test_otel_replay_datagen.py::TestSessionChatCompletionAPIData::test_non_streaming_captures_output
tests/test_output_len_special_tokens.py::test_chat_streaming_output_len_excludes_special_tokens
tests/test_output_len_special_tokens.py::test_chat_unary_output_len_excludes_special_tokens
tests/test_output_len_special_tokens.py::test_completion_streaming_output_len_excludes_special_tokens
tests/test_output_len_special_tokens.py::test_completion_unary_output_len_excludes_special_tokens
tests/test_reasoning_output_support.py::TestReasoningFieldFallback::test_non_streaming_reasoning_field_name
tests/test_reasoning_output_support.py::TestReasoningFieldFallback::test_reasoning_preferred_over_reasoning_content
tests/test_reasoning_output_support.py::TestReasoningFieldFallback::test_streaming_reasoning_field_name
tests/test_reasoning_output_support.py::TestReasoningNonStreaming::test_empty_reasoning_content
tests/test_reasoning_output_support.py::TestReasoningNonStreaming::test_no_reasoning_content
tests/test_reasoning_output_support.py::TestReasoningNonStreaming::test_null_reasoning_content
tests/test_reasoning_output_support.py::TestReasoningNonStreaming::test_reasoning_combined_with_content
tests/test_reasoning_output_support.py::TestReasoningNonStreaming::test_reasoning_only_no_content
tests/test_reasoning_output_support.py::TestReasoningNonStreaming::test_reasoning_with_tool_calls
tests/test_reasoning_output_support.py::TestReasoningRegistryIntegration::test_output_message_has_separate_fields
tests/test_reasoning_output_support.py::TestReasoningRegistryIntegration::test_registry_message_without_reasoning_has_no_extra_fields
tests/test_reasoning_output_support.py::TestReasoningRegistryIntegration::test_streaming_output_message_has_separate_fields
tests/test_reasoning_output_support.py::TestReasoningStreaming::test_streaming_reasoning_chunks_combined
tests/test_reasoning_output_support.py::TestReasoningStreaming::test_streaming_reasoning_only_no_content
tests/test_reasoning_output_support.py::TestReasoningStreaming::test_streaming_without_reasoning
tests/test_streaming_multi_token_chunks.py::test_multi_token_chunks_count_tokens_not_chunks
tests/test_streaming_multi_token_chunks.py::test_multi_token_chunks_match_server_usage
tests/test_streaming_response_order.py::test_non_streaming_reads_body
tests/test_streaming_response_order.py::test_streaming_parser_receives_content
```

</details>

## LitServe #730

[Lightning-AI/LitServe #730](https://github.com/Lightning-AI/LitServe/pull/730): branch `58f54e7`, base `62fed68`.

- Tests selected: 5
- Failed only in the merged code: `tests/unit/test_loops.py::test_default_continuous_batching_prefill`, the test that broke main
- Time: about 6 s (`5.578 total`, from a second run of the same command right after the one whose lines are shown)

```
✗ 1 test of the 5 that reach both sides' changes fails only in git's merge of 
main into b
  Every call fits. What a function does changed.

tests/unit/test_loops.py::test_default_continuous_batching_prefill  V...
    reaches decode_request() in src/litserve/api.py, changed on b → 
```

<details><summary>The 5 selected test ids</summary>

```
tests/unit/test_loops.py::test_continuous_batching_prefill
tests/unit/test_loops.py::test_continuous_batching_run
tests/unit/test_loops.py::test_default_continuous_batching_prefill
tests/unit/test_loops.py::test_run_single_loop_with_async
tests/unit/test_loops.py::test_run_streaming_loop_with_async
```

</details>

## NeMo RL #3391

[NVIDIA-NeMo/RL #3391](https://github.com/NVIDIA-NeMo/RL/pull/3391): branch `f270519`, base `5197ed7`. The test command was `<python> -m pytest --maxfail=0`, because the repository's pytest settings add `-x`, which stops at the first failure.

- Tests selected: 98; the search for tests was cut at 300 files
- Failed only in the merged code: `tests/unit/algorithms/test_grpo.py::test_setup_initializes_noncolocated_dynamo_with_nemo_gym` and `tests/unit/algorithms/test_grpo.py::test_setup_starts_nemo_gym_for_trtllm`, both asserting the old arguments of `spinup_nemo_gym_actor`
- Exit code: 1
- Time: about 82 s (`1:21.89 total`)

```
✗ 2 tests of the 98 that reach both sides' changes fail only in git's merge of 
main into b; the search for tests was cut short
  Every call fits. What a function does changed.

tests/unit/algorithms/test_grpo.py::test_setup_initializes_noncolocated_dynamo_w
ith_nemo_gym  
    reaches configure_generation_config() in 
nemo_rl/models/generation/__init__.py, changed on b
    reaches setup() in nemo_rl/algorithms/grpo.py, changed on main and b
    reaches _should_use_async_rollouts() in nemo_rl/algorithms/grpo.py, changed 
on b → setup()
    reaches _should_use_nemo_gym() in nemo_rl/algorithms/grpo.py, changed on b →
setup()
    reaches create_weight_synchronizer() in nemo_rl/weight_sync/factory.py, 
changed on b → setup()
    reaches spinup_nemo_gym_actor() in nemo_rl/environments/nemo_gym.py, changed
on main → setup()
    reaches init_collective() in nemo_rl/models/policy/interfaces.py, changed on
b → setup()
    reaches init_collective() in nemo_rl/models/policy/lm_policy.py, changed on 
b → setup()
    reaches init_collective() in 
nemo_rl/models/generation/dynamo/dynamo_generation.py, changed on b → setup()
    reaches init_collective() in nemo_rl/models/generation/dynamo/refit.py, 
changed on b → setup()
    reaches init_collective() in 
nemo_rl/models/policy/workers/base_policy_worker.py, changed on b → setup()
```

The second failing test is listed later in the same output as `tests/unit/algorithms/test_grpo.py::test_setup_starts_nemo_gym_for_trtllm`.

<details><summary>The 98 selected test ids</summary>

```
tests/unit/algorithms/test_distillation.py::test_distillation_setup_nemo_gym_uses_deferred_vllm
tests/unit/algorithms/test_distillation.py::test_distillation_setup_non_colocated_smoke
tests/unit/algorithms/test_distillation.py::test_noncolocated_inference_requires_explicit_gpus_per_node_multi_node
tests/unit/algorithms/test_distillation.py::test_noncolocated_inference_requires_explicit_gpus_per_node_single_node
tests/unit/algorithms/test_grpo.py::TestValidateFunction::test_setup_rejects_val_sampling_outside_gym_vllm_path
tests/unit/algorithms/test_grpo.py::test_async_grpo_awaits_resume_after_refit_failure
tests/unit/algorithms/test_grpo.py::test_async_grpo_propagates_main_loop_collector_failure
tests/unit/algorithms/test_grpo.py::test_dynamo_rejects_colocated_inference_before_setup_side_effects
tests/unit/algorithms/test_grpo.py::test_grpo_train_collects_generation_logger_and_seq_metrics
tests/unit/algorithms/test_grpo.py::test_grpo_train_shutdown_on_epoch_completion
tests/unit/algorithms/test_grpo.py::test_initial_refit_completes_before_async_collection_starts
tests/unit/algorithms/test_grpo.py::test_noncolocated_inference_requires_explicit_gpus_per_node_multi_node
tests/unit/algorithms/test_grpo.py::test_noncolocated_inference_requires_explicit_gpus_per_node_single_node
tests/unit/algorithms/test_grpo.py::test_noncolocated_opd_teacher_must_fit_on_one_cluster_node
tests/unit/algorithms/test_grpo.py::test_setup_auto_enables_skip_reference_logprobs_with_legacy_policy_factory
tests/unit/algorithms/test_grpo.py::test_setup_initializes_noncolocated_dynamo_with_nemo_gym
tests/unit/algorithms/test_grpo.py::test_setup_starts_nemo_gym_for_trtllm
tests/unit/algorithms/test_grpo.py::test_stop_metric_missing_from_validation_fails_loudly
tests/unit/algorithms/test_grpo.py::test_training_stops_on_configured_pass_k_metric
tests/unit/algorithms/test_grpo_router_replay_async.py::test_async_grpo_r3_data_plane_directs_to_single_controller
tests/unit/experience/test_rollouts.py::test_run_async_nemo_gym_rollout_streams_complete_prompt_groups
tests/unit/models/generation/test_megatron_generation.py::test_megatron_generation_non_colocated_refit
tests/unit/models/generation/test_vllm_generation.py::test_vllm_generation_with_megatron_training
tests/unit/models/generation/test_vllm_generation.py::test_vllm_generation_with_megatron_training_moe_model
tests/unit/models/policy/test_dtensor_worker.py::TestSingleGPUCluster::test_dtensor_single_gpu_logprob
tests/unit/models/policy/test_dtensor_worker.py::TestSingleGPUCluster::test_dtensor_single_gpu_training
tests/unit/models/policy/test_dtensor_worker.py::TestTwoGPUCluster::test_dtensor_loss_independent_of_microbatch_size_two_gpus
tests/unit/models/policy/test_dtensor_worker.py::TestTwoGPUCluster::test_dtensor_v1_policy_flops_range_check
tests/unit/models/policy/test_dtensor_worker_v2.py::test_dtensor_v2_mixed_precision_training_and_logprobs
tests/unit/models/policy/test_megatron_quant_worker.py::test_quant_megatron_checkpoint_save_restore
tests/unit/models/policy/test_megatron_quant_worker.py::test_quant_megatron_reference_policy
tests/unit/models/policy/test_megatron_quant_worker.py::test_quant_megatron_training
tests/unit/models/policy/test_megatron_worker.py::test_megatron_checkpoint_save_kill_and_restore
tests/unit/models/policy/test_megatron_worker.py::test_megatron_context_parallel_logprob_agreement
tests/unit/models/policy/test_megatron_worker.py::test_megatron_context_parallel_topk_agreement
tests/unit/models/policy/test_megatron_worker.py::test_megatron_context_parallel_training_agreement
tests/unit/models/policy/test_megatron_worker.py::test_megatron_dpo_linear_ce_fusion_agreement
tests/unit/models/policy/test_megatron_worker.py::test_megatron_dpo_training
tests/unit/models/policy/test_megatron_worker.py::test_megatron_grad_norm_invariant_to_number_of_microbatches
tests/unit/models/policy/test_megatron_worker.py::test_megatron_gradient_norm_consistency_across_parallelism
tests/unit/models/policy/test_megatron_worker.py::test_megatron_grpo_linear_ce_fusion_agreement
tests/unit/models/policy/test_megatron_worker.py::test_megatron_loss_independent_of_microbatch_size
tests/unit/models/policy/test_megatron_worker.py::test_megatron_policy_flops_range_check
tests/unit/models/policy/test_megatron_worker.py::test_megatron_reference_policy_functionality
tests/unit/models/policy/test_megatron_worker.py::test_megatron_sft_linear_ce_fusion_agreement
tests/unit/models/policy/test_megatron_worker.py::test_megatron_sft_training
tests/unit/models/value/test_dtensor_value_worker.py::test_value_worker_checkpoint_save_and_load
tests/unit/models/value/test_megatron_value_worker.py::test_value_worker_checkpoint_save_and_load
tests/unit/single_controller/test_sampler_interface.py::TestDefaultEvictSkipsUnready::test_windowed_evict_drops_ready_below_window
tests/unit/single_controller/test_sampler_interface.py::TestDefaultEvictSkipsUnready::test_windowed_evict_skips_unready_stale
tests/unit/single_controller/test_sampler_interface.py::TestInOrderEvictMatchesSelect::test_future_target_not_evicted_even_if_weight_out_of_window
tests/unit/single_controller/test_sampler_interface.py::TestInOrderEvictMatchesSelect::test_past_target_ready_slot_is_evicted
tests/unit/single_controller/test_sampler_interface.py::TestInOrderEvictMatchesSelect::test_unready_slot_is_never_evicted
tests/unit/single_controller/test_sampler_interface.py::TestInOrderSelect::test_matches_target_step_ignoring_weight_window
tests/unit/single_controller/test_sampler_interface.py::TestInOrderSelect::test_non_matching_target_not_selected
tests/unit/single_controller/test_sampler_interface.py::TestReadyFirstSelect::test_mixes_ready_weight_versions_in_buffer_order
tests/unit/single_controller/test_sampler_interface.py::TestReadyFirstSelect::test_no_eviction_keeps_late_straggler_selectable
tests/unit/single_controller/test_sampler_interface.py::TestWeightFifoSelect::test_drains_oldest_in_window_weight_first
tests/unit/single_controller/test_sampler_interface.py::TestWeightFifoSelect::test_empty_window_returns_none
tests/unit/single_controller/test_sampler_interface.py::TestWeightFifoSelect::test_waits_for_partial_oldest_batch
tests/unit/single_controller/test_sampler_interface.py::TestWindowedSelect::test_below_min_returns_none
tests/unit/single_controller/test_sampler_interface.py::TestWindowedSelect::test_freshest_first_orders_by_lag
tests/unit/single_controller/test_sampler_interface.py::TestWindowedSelect::test_selects_ready_groups_in_window
tests/unit/single_controller/test_sampler_interface.py::TestWindowedSelect::test_unready_excluded
tests/unit/single_controller/test_sc_checkpointing.py::TestDataloaderState::test_setup_missing_dataloader_state_raises
tests/unit/single_controller/test_sc_checkpointing.py::TestDataloaderState::test_setup_restores_dataloader_state
tests/unit/single_controller/test_sc_checkpointing.py::TestSaveTrigger::test_rollout_exhaustion_saves_final_checkpoint
tests/unit/single_controller/test_sc_checkpointing.py::TestSetupResumeWiring::test_setup_forwards_latest_resume_paths
tests/unit/single_controller/test_sc_checkpointing.py::TestSetupResumeWiring::test_setup_forwards_pretrained_checkpoint
tests/unit/single_controller/test_sc_checkpointing.py::TestSetupResumeWiring::test_setup_fresh_start_passes_none_paths
tests/unit/single_controller/test_single_controller.py::test_train_pump_fails_if_rollout_exhausts_during_partial_step
tests/unit/single_controller/test_single_controller.py::test_train_pump_keeps_train_buffers_once_the_step_is_open
tests/unit/single_controller/test_single_controller.py::test_train_pump_logs_nonzero_stale_group_metrics
tests/unit/single_controller/test_single_controller.py::test_train_pump_stops_after_rollout_exhaustion_and_buffer_drain
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_custom_partition_id
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_env_handles_sourced_from_setup_response_data
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_invalid_config_fails_before_setup_factories
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_max_num_steps_capped_by_dataloader_epochs
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_max_num_steps_capped_by_self
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_megatron_train_iters_capped_by_dataloader_epochs
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_megatron_train_iters_capped_by_max_num_steps
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_megatron_train_iters_not_set_when_disabled
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_megatron_train_iters_with_unbounded_epochs
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_multiple_dataloader_not_supported
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_nemo_gym_generation_init_time_includes_reserve_time
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_nemo_gym_noncolocated_finishes_deferred_load
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_nemo_gym_records_timing_metrics
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_nemo_gym_rejects_non_vllm_backend
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_nemo_gym_uses_deferred_vllm_load
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_nemo_gym_wires_env_handle
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_raises_when_data_plane_disabled
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_ready_first_sampler_rejects_incompatible_loss_config
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_returns_actor_args
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_router_replay_requires_routes_in_tq_buffer
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_setup_timing_backend_agnostic_for_sglang
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_setup_timing_populated_for_colocated_vllm
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_setup_timing_populated_for_noncolocated_vllm
tests/unit/single_controller/test_single_controller_setup.py::TestSetup::test_weight_sync_factory_args
```

</details>
