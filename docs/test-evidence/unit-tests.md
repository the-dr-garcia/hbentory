# Unit and service tests

Run on 2026-12-07 16:44. Each list is the verbatim result of the command shown.

## `backoffice/` — `pytest -v`

```
tests/test_product_client.py::test_product_exists_by_sku PASSED
tests/test_product_client.py::test_numeric_id_is_not_a_sku PASSED
tests/test_product_client.py::test_server_error_and_network_error_are_unavailable PASSED
tests/test_product_client.py::test_catalog_reads_every_page PASSED
tests/test_product_client.py::test_search_sends_filters PASSED
tests/test_product_client.py::test_categories PASSED
tests/test_stock_rules.py::test_common_user_requires_branch PASSED
tests/test_stock_rules.py::test_admin_cannot_have_branch PASSED
tests/test_stock_rules.py::test_only_one_admin PASSED
tests/test_stock_rules.py::test_db_rejects_negative_quantity PASSED
tests/test_stock_rules.py::test_one_row_per_branch_and_sku PASSED
tests/test_stock_rules.py::test_password_is_hashed PASSED
tests/test_stock_rules.py::test_add_then_add_accumulates PASSED
tests/test_stock_rules.py::test_quantity_must_be_positive_integer[0] PASSED
tests/test_stock_rules.py::test_quantity_must_be_positive_integer[-3] PASSED
tests/test_stock_rules.py::test_quantity_must_be_positive_integer[1.5] PASSED
tests/test_stock_rules.py::test_quantity_must_be_positive_integer[abc] PASSED
tests/test_stock_rules.py::test_quantity_must_be_positive_integer[] PASSED
tests/test_stock_rules.py::test_quantity_must_be_positive_integer[True] PASSED
tests/test_stock_rules.py::test_quantity_must_be_positive_integer[None] PASSED
tests/test_stock_rules.py::test_quantity_must_be_positive_integer[-2] PASSED
tests/test_stock_rules.py::test_unknown_product_rejected PASSED
tests/test_stock_rules.py::test_product_api_down_fails_closed PASSED
tests/test_stock_rules.py::test_cannot_remove_more_than_available PASSED
tests/test_stock_rules.py::test_remove_to_zero_hides_from_listing PASSED
tests/test_stock_rules.py::test_remove_missing_row PASSED
tests/test_stock_rules.py::test_unknown_branch_rejected PASSED
tests/test_stock_rules.py::test_admin_cannot_manage_stock PASSED
tests/test_stock_rules.py::test_deleted_user_cannot_manage_stock PASSED
tests/test_stock_rules.py::test_user_only_sees_own_branch PASSED
tests/test_web.py::test_login_redirects_by_role[admin-admin-pass-/admin/users] PASSED
tests/test_web.py::test_login_redirects_by_role[clerk-clerk-pass-/stock] PASSED
tests/test_web.py::test_login_redirects_by_role[CLERK-clerk-pass-/stock] PASSED
tests/test_web.py::test_session_cookie_flags PASSED
tests/test_web.py::test_bad_credentials_rejected_with_one_message[clerk-wrong] PASSED
tests/test_web.py::test_bad_credentials_rejected_with_one_message[ghost-clerk-pass] PASSED
tests/test_web.py::test_deleted_user_cannot_log_in PASSED
tests/test_web.py::test_deleted_user_loses_open_session PASSED
tests/test_web.py::test_logout PASSED
tests/test_web.py::test_old_hash_is_upgraded_at_login PASSED
tests/test_web.py::test_post_without_csrf_token_is_rejected PASSED
tests/test_web.py::test_every_route_is_classified PASSED
tests/test_web.py::test_anonymous_is_sent_to_login_everywhere[GET-/] PASSED
tests/test_web.py::test_anonymous_is_sent_to_login_everywhere[GET-/admin/users] PASSED
tests/test_web.py::test_anonymous_is_sent_to_login_everywhere[GET-/admin/users/new] PASSED
tests/test_web.py::test_anonymous_is_sent_to_login_everywhere[GET-/admin/users/{user_id}/edit] PASSED
tests/test_web.py::test_anonymous_is_sent_to_login_everywhere[GET-/stock] PASSED
tests/test_web.py::test_anonymous_is_sent_to_login_everywhere[GET-/stock/products] PASSED
tests/test_web.py::test_anonymous_is_sent_to_login_everywhere[POST-/admin/users/new] PASSED
tests/test_web.py::test_anonymous_is_sent_to_login_everywhere[POST-/admin/users/{user_id}/delete] PASSED
tests/test_web.py::test_anonymous_is_sent_to_login_everywhere[POST-/admin/users/{user_id}/edit] PASSED
tests/test_web.py::test_anonymous_is_sent_to_login_everywhere[POST-/stock/add] PASSED
tests/test_web.py::test_anonymous_is_sent_to_login_everywhere[POST-/stock/remove] PASSED
tests/test_web.py::test_admin_is_forbidden_on_every_stock_route[GET-/stock] PASSED
tests/test_web.py::test_admin_is_forbidden_on_every_stock_route[GET-/stock/products] PASSED
tests/test_web.py::test_admin_is_forbidden_on_every_stock_route[POST-/stock/add] PASSED
tests/test_web.py::test_admin_is_forbidden_on_every_stock_route[POST-/stock/remove] PASSED
tests/test_web.py::test_branch_user_is_forbidden_on_every_admin_route[GET-/admin/users] PASSED
tests/test_web.py::test_branch_user_is_forbidden_on_every_admin_route[GET-/admin/users/new] PASSED
tests/test_web.py::test_branch_user_is_forbidden_on_every_admin_route[GET-/admin/users/{user_id}/edit] PASSED
tests/test_web.py::test_branch_user_is_forbidden_on_every_admin_route[POST-/admin/users/new] PASSED
tests/test_web.py::test_branch_user_is_forbidden_on_every_admin_route[POST-/admin/users/{user_id}/delete] PASSED
tests/test_web.py::test_branch_user_is_forbidden_on_every_admin_route[POST-/admin/users/{user_id}/edit] PASSED
tests/test_web.py::test_user_service_refuses_non_admin_actor PASSED
tests/test_web.py::test_admin_gets_403_on_stock_routes PASSED
tests/test_web.py::test_branch_user_cannot_delete_users PASSED
tests/test_web.py::test_admin_creates_branch_user_who_can_log_in PASSED
tests/test_web.py::test_create_user_validation[form0-already taken] PASSED
tests/test_web.py::test_create_user_validation[form1-3-50 characters] PASSED
tests/test_web.py::test_create_user_validation[form2-at least 8] PASSED
tests/test_web.py::test_create_user_validation[form3-Choose a branch] PASSED
tests/test_web.py::test_create_user_validation[form4-does not exist] PASSED
tests/test_web.py::test_admin_changes_branch_and_password PASSED
tests/test_web.py::test_admin_keeps_session_after_changing_own_password PASSED
tests/test_web.py::test_admin_cannot_get_a_branch PASSED
tests/test_web.py::test_soft_delete_keeps_the_row PASSED
tests/test_web.py::test_admin_cannot_be_deleted PASSED
tests/test_web.py::test_add_and_remove_stock PASSED
tests/test_web.py::test_branch_comes_from_session_not_form PASSED
tests/test_web.py::test_cannot_remove_more_than_available PASSED
tests/test_web.py::test_invalid_add_is_rejected[form0-does not exist in the Product API] PASSED
tests/test_web.py::test_invalid_add_is_rejected[form1-positive integer] PASSED
tests/test_web.py::test_invalid_add_is_rejected[form2-positive integer] PASSED
tests/test_web.py::test_invalid_add_is_rejected[form3-positive integer] PASSED
tests/test_web.py::test_add_fails_closed_when_product_api_is_down PASSED
tests/test_web.py::test_stock_page_still_works_when_product_api_is_down PASSED
tests/test_web.py::test_listing_shows_only_own_branch_with_stock PASSED
tests/test_web.py::test_consult_stock PASSED
tests/test_web.py::test_stock_pages_say_which_branch[/stock] PASSED
tests/test_web.py::test_stock_pages_say_which_branch[/stock/products] PASSED
tests/test_web.py::test_messages_name_the_branch PASSED
tests/test_web.py::test_soft_delete_keeps_stock_records PASSED
tests/test_web.py::test_moving_a_user_moves_their_work_not_the_stock PASSED
tests/test_web.py::test_catalog_shows_api_details_and_branch_quantity PASSED
tests/test_web.py::test_catalog_search_and_category PASSED
tests/test_web.py::test_catalog_when_product_api_is_down PASSED
tests/test_web.py::test_add_from_catalog_returns_to_it PASSED
tests/test_web.py::test_return_to_cannot_leave_stock_pages[https://evil.example/x] PASSED
tests/test_web.py::test_return_to_cannot_leave_stock_pages[//evil.example/x] PASSED
tests/test_web.py::test_return_to_cannot_leave_stock_pages[/admin/users] PASSED
tests/test_web.py::test_return_to_cannot_leave_stock_pages[/stockade] PASSED
tests/test_web.py::test_invalid_values_get_an_html_400[/stock/products?page=abc] PASSED
tests/test_web.py::test_invalid_values_get_an_html_400[/admin/users/abc/edit] PASSED
============================ 103 passed in 18.34s =============================
```

## `product_mcp_server/` — `pytest -v`

```
tests/test_orders.py::test_single_branches_listed_when_one_can_fill_everything PASSED
tests/test_orders.py::test_smallest_split_when_no_single_branch_can PASSED
tests/test_orders.py::test_split_takes_from_the_biggest_holder_first PASSED
tests/test_orders.py::test_split_prefers_two_branches_over_three PASSED
tests/test_orders.py::test_among_equal_splits_the_one_with_more_spare_units_wins PASSED
tests/test_orders.py::test_shortage_reports_everything_available_and_what_is_missing PASSED
tests/test_orders.py::test_no_branches_at_all PASSED
tests/test_stock_tools.py::test_list_branches PASSED
tests/test_stock_tools.py::test_product_stock_across_branches PASSED
tests/test_stock_tools.py::test_product_stock_unknown_sku PASSED
tests/test_stock_tools.py::test_product_stock_when_product_api_is_down_still_gives_quantities PASSED
tests/test_stock_tools.py::test_branch_stock_by_code_or_name[GDL-01] PASSED
tests/test_stock_tools.py::test_branch_stock_by_code_or_name[gdl-01] PASSED
tests/test_stock_tools.py::test_branch_stock_by_code_or_name[Guadalajara] PASSED
tests/test_stock_tools.py::test_branch_stock_by_code_or_name[chapultepec] PASSED
tests/test_stock_tools.py::test_branch_not_found_lists_branches PASSED
tests/test_stock_tools.py::test_ambiguous_branch PASSED
tests/test_stock_tools.py::test_order_single_branch PASSED
tests/test_stock_tools.py::test_order_split_and_duplicate_lines_add_up PASSED
tests/test_stock_tools.py::test_order_shortage_and_unknown_sku PASSED
tests/test_stock_tools.py::test_order_rejects_bad_input[items0] PASSED
tests/test_stock_tools.py::test_order_rejects_bad_input[items1] PASSED
tests/test_stock_tools.py::test_order_rejects_bad_input[items2] PASSED
tests/test_stock_tools.py::test_order_rejects_bad_input[items3] PASSED
tests/test_stock_tools.py::test_stock_db_down_is_reported_clearly[list_branches-args0] PASSED
tests/test_stock_tools.py::test_stock_db_down_is_reported_clearly[get_product_stock-args1] PASSED
tests/test_stock_tools.py::test_stock_db_down_is_reported_clearly[get_branch_stock-args2] PASSED
tests/test_stock_tools.py::test_stock_db_down_is_reported_clearly[find_branches_for_order-args3] PASSED
tests/test_tools.py::test_tool_definitions PASSED
tests/test_tools.py::test_list_products_success_and_paging PASSED
tests/test_tools.py::test_last_page_has_no_next_offset PASSED
tests/test_tools.py::test_empty_list_is_a_result_not_an_error PASSED
tests/test_tools.py::test_unknown_category_lists_valid_ones PASSED
tests/test_tools.py::test_known_category_with_no_match_is_not_an_error PASSED
tests/test_tools.py::test_list_products_rejects_out_of_range_arguments[args0] PASSED
tests/test_tools.py::test_list_products_rejects_out_of_range_arguments[args1] PASSED
tests/test_tools.py::test_list_products_rejects_out_of_range_arguments[args2] PASSED
tests/test_tools.py::test_list_products_rejects_out_of_range_arguments[args3] PASSED
tests/test_tools.py::test_list_categories PASSED
tests/test_tools.py::test_get_product_success_case_insensitive PASSED
tests/test_tools.py::test_get_product_not_found PASSED
tests/test_tools.py::test_get_product_requires_exact_sku_match PASSED
tests/test_tools.py::test_invalid_identifiers_never_reach_the_api[1-looks like a numeric id] PASSED
tests/test_tools.py::test_invalid_identifiers_never_reach_the_api[-is not a valid SKU] PASSED
tests/test_tools.py::test_invalid_identifiers_never_reach_the_api[../health-is not a valid SKU] PASSED
tests/test_tools.py::test_invalid_identifiers_never_reach_the_api[HB LAP-is not a valid SKU] PASSED
tests/test_tools.py::test_invalid_identifiers_never_reach_the_api[search?q=x-is not a valid SKU] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[list_products-args0-/api/v1/products-connection refused] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[list_products-args0-/api/v1/products-timeout] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[list_products-args0-/api/v1/products-503 (force_error)] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[list_products-args0-/api/v1/products-500 html] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[get_product-args1-/api/v1/products/HB-LAP-1001-connection refused] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[get_product-args1-/api/v1/products/HB-LAP-1001-timeout] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[get_product-args1-/api/v1/products/HB-LAP-1001-503 (force_error)] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[get_product-args1-/api/v1/products/HB-LAP-1001-500 html] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[list_categories-args2-/api/v1/categories-connection refused] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[list_categories-args2-/api/v1/categories-timeout] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[list_categories-args2-/api/v1/categories-503 (force_error)] PASSED
tests/test_tools.py::test_api_down_is_reported_clearly[list_categories-args2-/api/v1/categories-500 html] PASSED
tests/test_tools.py::test_undocumented_answers_are_reported_clearly[response0-HTTP 400 (Bad limit.)] PASSED
tests/test_tools.py::test_undocumented_answers_are_reported_clearly[response1-not JSON] PASSED
tests/test_tools.py::test_undocumented_answers_are_reported_clearly[response2-unexpected format] PASSED
============================= 62 passed in 6.71s ==============================
```

## `ai_service/` — `pytest -v`

```
tests/test_agent.py::test_product_details_flow_uses_tools_and_records_them PASSED
tests/test_agent.py::test_question_is_a_user_message_after_the_rules PASSED
tests/test_agent.py::test_system_prompt_lists_every_question_type_and_the_out_of_scope_reply PASSED
tests/test_agent.py::test_out_of_scope_outcome PASSED
tests/test_agent.py::test_tool_errors_reach_the_model_and_the_record PASSED
tests/test_agent.py::test_sku_not_returned_by_any_tool_triggers_one_retry PASSED
tests/test_agent.py::test_answer_still_ungrounded_after_retry_is_replaced PASSED
tests/test_agent.py::test_sku_from_the_question_or_an_error_is_grounded PASSED
tests/test_agent.py::test_branch_codes_are_not_mistaken_for_skus PASSED
tests/test_agent.py::test_step_limit PASSED
tests/test_agent.py::test_tool_budget_stops_extra_calls PASSED
tests/test_agent.py::test_invalid_tool_arguments_are_not_executed PASSED
tests/test_api.py::test_ask_returns_a_grounded_answer PASSED
tests/test_api.py::test_debug_mode_shows_tool_calls PASSED
tests/test_api.py::test_tool_calls_are_logged PASSED
tests/test_api.py::test_invalid_questions[payload0-Please type a question.] PASSED
tests/test_api.py::test_invalid_questions[payload1-Please keep the question under 500 characters.] PASSED
tests/test_api.py::test_invalid_questions[payload2-Send JSON like] PASSED
tests/test_api.py::test_invalid_questions[payload3-Send JSON like] PASSED
tests/test_api.py::test_llm_not_configured PASSED
tests/test_api.py::test_llm_failing_mid_answer PASSED
tests/test_api.py::test_mcp_server_unreachable PASSED
tests/test_api.py::test_question_types_hide_tool_names PASSED
tests/test_api.py::test_health PASSED
tests/test_toolbox.py::test_schema_refs_are_inlined_and_titles_dropped PASSED
tests/test_toolbox.py::test_schema_without_properties_gets_an_empty_object PASSED
tests/test_toolbox.py::test_results_become_compact_json_and_errors_lose_the_sdk_prefix PASSED
tests/test_toolbox.py::test_large_results_are_truncated PASSED
tests/test_toolbox.py::test_unreachable_mcp_server PASSED
============================= 29 passed in 3.65s ==============================
```

## `client_web/` — `node --test tests/`

```
✔ answers are escaped before any formatting
✔ bold, code, bullets and numbered lists
✔ plain lines stay one paragraph with line breaks; headings become bold
✔ escapeHtml covers quotes
✔ a question is trimmed and sent as JSON
✔ debug tool calls are passed through when present
✔ empty and too-long questions never reach the network
✔ failure: 503 with the service's own message
✔ failure: 422 validation message
✔ failure: 429 from nginx
✔ failure: 502 HTML page from nginx
✔ failure: 504 from nginx (AI service unreachable)
✔ failure: network failure
✔ failure: 200 without an answer
✔ the client gives up after its timeout
✔ examples come from the service, one per question type
ℹ tests 16
ℹ pass 16
ℹ fail 0
```
