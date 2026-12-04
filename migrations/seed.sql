INSERT INTO audit_sequence_state(singleton_id,last_seq) VALUES (1,0) ON CONFLICT DO NOTHING;
INSERT INTO global_agent_control(singleton_id,changed_by,reason) VALUES (1,'bootstrap','Initial L1 default') ON CONFLICT DO NOTHING;
INSERT INTO services(id,name,owning_team,on_edge_path,control_plane_objects) VALUES
 ('gateway-edge','Edge gateway','TEAM-PLATFORM',true,'[]'),
 ('payments-api','Payments API','TEAM-PAYMENTS',true,'["Deployment/payments-api","Rollout/payments-api","VirtualService/payments-to-ledger"]'),
 ('ledger-service','Ledger core','TEAM-LEDGER',true,'["DestinationRule/ledger-service","DestinationRule/ledger-service-canary","Service/ledger-service"]'),
 ('kyc-service','Identity and KYC','TEAM-RISK',true,'[]'),
 ('fx-rates-service','FX rates','TEAM-PLATFORM',true,'["DestinationRule/fx-rates-service"]'),
 ('fx-rates-cache','FX rates cache','TEAM-PLATFORM',false,'["DestinationRule/fx-rates-cache"]'),
 ('settlement-service','Settlement','TEAM-SETTLEMENT',false,'[]'),
 ('notification-service','Notifications','TEAM-PLATFORM',false,'[]')
ON CONFLICT (id) DO NOTHING;
INSERT INTO service_dependencies(caller_service_id,callee_service_id,is_edge_critical) VALUES
 ('gateway-edge','payments-api',true), ('payments-api','ledger-service',true),
 ('payments-api','kyc-service',true), ('payments-api','fx-rates-service',true)
ON CONFLICT DO NOTHING;
INSERT INTO demo_actors(actor_id,role,display_name,owned_teams) VALUES
 ('sre-demo','sre','On-call SRE','[]'),
 ('platform-demo','platform_engineer','Platform engineer','["TEAM-PLATFORM"]'),
 ('service-owner-demo','service_owner','Service owner','["TEAM-PAYMENTS"]'),
 ('manager-demo','engineering_manager','Engineering manager','[]'),
 ('viewer-demo','viewer','Viewer','[]'),
 ('security-demo','security_reviewer','Security reviewer','[]')
ON CONFLICT (actor_id) DO NOTHING;
-- JSON page_windows shape is an explicit implementation choice; match API DTO.
INSERT INTO slo_configs(id,service,exclusions,page_windows)
SELECT 'SLO-'||id,id,
 '{"exclude_canary":true,"exclude_mesh_rejected":true,"exclude_retries":true}'::jsonb,
 '[{"tier":1,"long_minutes":60,"short_minutes":5,"threshold":14.4},{"tier":2,"long_minutes":360,"short_minutes":30,"threshold":6},{"tier":3,"long_minutes":1440,"short_minutes":120,"threshold":3},{"tier":4,"long_minutes":4320,"short_minutes":360,"threshold":1}]'::jsonb
FROM services WHERE on_edge_path ON CONFLICT (service) DO NOTHING;
INSERT INTO slo_config_history(slo_id,config_version,config_snapshot,changed_by)
SELECT id,config_version,to_jsonb(s),'bootstrap' FROM slo_configs s
ON CONFLICT DO NOTHING;
-- FL client aliases are proposed seed identities, not trained models.
INSERT INTO fl_clients(id,client_name) VALUES
 ('FL-PAYMENTS','Payments'), ('FL-LEDGER','Ledger'), ('FL-RISK','Risk')
ON CONFLICT DO NOTHING;

-- Example allocation workflow: BEGIN; lock aggregate; SELECT mu_allocate_audit_range(1);
-- INSERT domain_events using that sequence; update projection and insert outbox; COMMIT.
-- Never reserve audit range in a separate transaction. Application verifies all IDs,
-- exact approval/digest/expiry, scoped evidence, SLO version, global controls,
-- FL quorum/accepted update set, model promotion receipt and chain readback.
-- Use AES-256-GCM in the application before insertion; no keys stored in this SQL.
