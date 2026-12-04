#!/usr/bin/env ruby

require "digest"
require "fileutils"
require "json"
require "pathname"
require "time"
require "yaml"

CONFIG_PATH = File.expand_path("../workflow-stage-config.yaml", __dir__)
CONFIG_DIR = File.dirname(CONFIG_PATH)
TERMINALS = %w[done halt].freeze
USAGE = "usage: workflow_stage.rb validate | validate-skills | status --record-dir DIR | " \
        "candidate-manifest [--base-dir DIR] FILE... | " \
        "enter PLAYBOOK STEP [--record-dir DIR] [--verify-candidate] [--base-dir DIR] | " \
        "finish PLAYBOOK STEP [--record-dir DIR] [--verify-candidate] [--base-dir DIR]"

def check(condition, message)
  raise ArgumentError, message unless condition
end

def skill_specs(track)
  methods = track.fetch("methods", [])
  check(methods.is_a?(Array) && methods.all? { |method| method.is_a?(Hash) },
        "methods must be an array of objects")
  [track, *methods]
end

def validate_config(config)
  check(config.fetch("version") == 1, "unsupported config version")
  stages = config.fetch("stages")
  stages.each do |name, stage|
    tracks = stage.fetch("tracks")
    ids = tracks.map { |track| track.fetch("id") }
    check(ids.uniq == ids, "#{name}: duplicate track ID")
    tracks.flat_map { |track| skill_specs(track) }.each do |spec|
      condition = spec.fetch("when")
      check(condition.is_a?(String) && condition.match?(/\A[a-z][a-z0-9_]*\z/), "#{name}: invalid track trigger")
      reference = spec.fetch("skill")
      check(reference.is_a?(String) && reference.match?(%r{\A[a-z0-9-]+/[a-z0-9-]+\z}), "#{name}: invalid skill reference")
    end
  end
  bindings = config.fetch("skill_bindings", {})
  check(bindings.is_a?(Hash), "skill_bindings must be an object")
  specs = stages.values.flat_map { |stage| stage.fetch("tracks") }.flat_map { |track| skill_specs(track) }
  bindings.each_key do |reference|
    check(specs.any? { |spec| spec.fetch("skill") == reference },
          "binding for unconfigured Skill: #{reference}")
    check_binding(bindings[reference], reference)
  end
  config.fetch("playbooks").each do |name, playbook|
    steps = playbook.fetch("steps")
    verify_index = steps.index("verify")
    post_verify = verify_index ? steps[verify_index + 1] : nil
    valid_sequence = steps.uniq == steps && verify_index && verify_index > 0 &&
                     (verify_index == steps.length - 1 ||
                      (verify_index == steps.length - 2 && post_verify == "deliver"))
    check(valid_sequence, "#{name}: invalid step sequence")
    check((steps & TERMINALS).empty?, "#{name}: reserved step name")
    triggers = playbook.fetch("triggers", {})
    check(triggers.is_a?(Hash), "#{name}: triggers must be an object")
    used_triggers = steps.flat_map do |step|
      tracks = stages[step]&.fetch("tracks") || []
      tracks.flat_map { |track| skill_specs(track).map { |spec| spec.fetch("when") } }
    end.uniq - ["always"]
    missing_triggers = used_triggers - triggers.keys
    check(missing_triggers.empty?, "#{name}: missing triggers: #{missing_triggers.join(', ')}")
    unknown_triggers = triggers.keys - used_triggers
    check(unknown_triggers.empty?, "#{name}: unused triggers: #{unknown_triggers.join(', ')}")
    triggers.each do |condition, labels|
      check(labels.is_a?(Array) && !labels.empty? && labels.all? { |label| label.is_a?(String) && !label.strip.empty? },
            "#{name}/#{condition}: expected a nonempty array of risk labels")
    end
    available = []
    steps.each do |step|
      stage = stages[step]
      if stage
        missing = stage.fetch("inputs") - available
        check(missing.empty?, "#{name}/#{step}: missing upstream producers: #{missing.join(', ')}")
      end
      output = stage ? stage.fetch("output") : playbook.fetch("produces").fetch(step)
      check(!available.include?(output), "#{name}: duplicate producer for #{output}")
      available << output
    end

    if post_verify == "deliver"
      deliver_stage = stages["deliver"]
      check(deliver_stage, "#{name}: deliver step requires stages.deliver")
      deliver_inputs = deliver_stage.fetch("inputs")
      check(deliver_inputs.include?("candidate") && deliver_inputs.include?("verification_record"),
            "#{name}: deliver stage must consume candidate and verification_record")
    end

    routes = playbook.fetch("on_verify")
    check(routes.keys.sort == stages.fetch("verify").fetch("outcomes").sort,
          "#{name}: verify routes must cover exactly the configured outcomes")
    expected_pass = post_verify || "done"
    check(routes["pass"] == expected_pass && routes["blocked"] == "halt",
          "#{name}: pass must route to #{expected_pass} and blocked to halt")
    routes.each do |outcome, target|
      next if %w[pass blocked].include?(outcome)

      check(steps[0...verify_index].include?(target), "#{name}/#{outcome}: invalid rollback target #{target}")
    end
  end
end

def artifact(artifacts, name, fields)
  value = artifacts.fetch(name) { raise ArgumentError, "missing artifact: #{name}" }
  check(value.is_a?(Hash), "#{name}: expected an object")
  missing = fields.reject { |key| value.key?(key) && !value[key].nil? }
  check(missing.empty?, "#{name}: missing fields: #{missing.join(', ')}")
  value
end

def check_binding(path, reference)
  check(path.is_a?(String) && !path.strip.empty? && File.basename(path) == "SKILL.md",
        "expected a SKILL.md binding for #{reference}")
end

def resolve_calls(tracks, bindings)
  check(bindings.is_a?(Hash), "skill_bindings must be an object")
  tracks.map do |track|
    reference = track.fetch("skill")
    binding = bindings.fetch(reference) { raise ArgumentError, "missing SKILL.md binding: #{reference}" }
    check_binding(binding, reference)
    path = File.expand_path(binding, CONFIG_DIR)
    check(File.file?(path) && File.readable?(path),
          "unreadable SKILL.md for #{reference}: #{binding}")
    resolved = File.realpath(path)
    check(File.basename(resolved) == "SKILL.md", "invalid skill file for #{reference}")
    track.merge("invocation" => {
      "method" => "read_skill_file",
      "path" => resolved,
      "resource_dir" => File.dirname(resolved)
    })
  end
end

def parse_args(argv)
  positional = []
  options = {}
  index = 0
  stop_options = false
  while index < argv.length
    arg = argv[index]
    if stop_options || !arg.start_with?("-")
      positional << arg
    elsif arg == "--"
      stop_options = true
    elsif arg == "--verify-candidate"
      options[:verify_candidate] = true
    elsif arg == "--record-dir" || arg == "--base-dir"
      value = argv[index + 1]
      check(value && !value.strip.empty?, "#{arg} requires a directory path")
      options[arg == "--record-dir" ? :record_dir : :base_dir] = value
      index += 1
    elsif arg.start_with?("--record-dir=", "--base-dir=")
      flag, value = arg.split("=", 2)
      check(value && !value.strip.empty?, "#{flag} requires a directory path")
      options[flag == "--record-dir" ? :record_dir : :base_dir] = value
    else
      raise ArgumentError, "unknown option: #{arg}"
    end
    index += 1
  end
  [positional, options]
end

def canonical_manifest_revision(file_sha256)
  payload = file_sha256.keys.sort.map { |path| "#{file_sha256.fetch(path)}  #{path}\n" }.join
  "sha256:#{Digest::SHA256.hexdigest(payload)}"
end

def validate_canonical_relative_path(rel_path, label)
  check(rel_path.is_a?(String) && !rel_path.strip.empty?, "#{label}: invalid file path")
  segments = rel_path.split("/", -1)
  valid_path = !rel_path.match?(/[\x00\r\n]/) &&
               !Pathname.new(rel_path).absolute? &&
               !rel_path.include?("\\") &&
               segments.none? { |segment| segment.empty? || segment == "." || segment == ".." }
  check(valid_path, "#{label}: path must be relative inside project: #{rel_path}")
end

def validate_file_sha256_map(map, label)
  check(map.is_a?(Hash) && !map.empty?, "#{label} must be a nonempty object")
  map.each do |rel_path, digest|
    validate_canonical_relative_path(rel_path, label)
    check(digest.is_a?(String) && digest.match?(/\A[0-9a-f]{64}\z/),
          "#{label}: invalid sha256 digest for #{rel_path}")
  end
end

def check_manifest_revision_consistency(file_sha256, candidate, message)
  revision = candidate.fetch("revision")
  return unless revision.is_a?(String) && revision.start_with?("sha256:")

  expected_rev = canonical_manifest_revision(file_sha256)
  check(revision == expected_rev, message)
end

def build_candidate_manifest(paths, base_dir)
  check(!paths.empty?, "candidate-manifest requires at least one file path")
  check(File.directory?(base_dir), "base_dir is not a directory: #{base_dir}")
  base_real = File.realpath(base_dir)
  base_pathname = Pathname.new(base_real)
  entries = {}
  paths.each do |input_path|
    check(input_path.is_a?(String) && !input_path.strip.empty?, "invalid candidate file path")
    full = Pathname.new(input_path).absolute? ? input_path : File.join(base_real, input_path)
    check(File.file?(full) && File.readable?(full), "unreadable candidate file: #{input_path}")
    real = File.realpath(full)
    rel = Pathname.new(real).relative_path_from(base_pathname).to_s
    check(!rel.empty? && rel != "." && rel != ".." && !rel.start_with?("../"),
          "candidate file escapes base_dir: #{input_path}")
    validate_canonical_relative_path(rel, "candidate.file_sha256")
    check(!entries.key?(rel), "duplicate candidate file: #{rel}")
    entries[rel] = Digest::SHA256.file(real).hexdigest
  end
  sorted = entries.keys.sort.to_h { |path| [path, entries.fetch(path)] }
  { revision: canonical_manifest_revision(sorted), file_sha256: sorted }
end

def verify_candidate_artifact(candidate, options)
  if candidate.key?("file_sha256")
    validate_file_sha256_map(candidate["file_sha256"], "candidate.file_sha256")
    check_manifest_revision_consistency(
      candidate["file_sha256"], candidate, "candidate: revision does not match file_sha256 manifest"
    )
  end
  return unless options[:verify_candidate]

  check(candidate.key?("file_sha256"), "candidate: missing file_sha256 for verification")
  base_dir = options[:base_dir] || CONFIG_DIR
  check(File.directory?(base_dir), "base_dir is not a directory: #{base_dir}")
  base_real = File.realpath(base_dir)
  base_pathname = Pathname.new(base_real)
  file_sha256 = candidate.fetch("file_sha256")
  file_sha256.each do |rel_path, expected_digest|
    full = File.join(base_real, rel_path)
    check(File.file?(full) && File.readable?(full), "candidate: missing or unreadable file: #{rel_path}")
    real = File.realpath(full)
    rel = Pathname.new(real).relative_path_from(base_pathname).to_s
    check(rel != ".." && !rel.start_with?("../"), "candidate: file escapes base_dir: #{rel_path}")
    actual_digest = Digest::SHA256.file(real).hexdigest
    check(actual_digest == expected_digest, "candidate: file_sha256 mismatch for #{rel_path}")
  end
end

def validate_verification_record(record, candidate)
  check(record.fetch("candidate_revision") == candidate.fetch("revision"),
        "verification_record: stale candidate revision")
  if record.key?("executor") && !record["executor"].nil?
    check(record["executor"].is_a?(String) && !record["executor"].strip.empty?,
          "verification_record: executor must be a nonempty string")
  end
  if record.key?("candidate_file_sha256") && !record["candidate_file_sha256"].nil?
    validate_file_sha256_map(record["candidate_file_sha256"], "verification_record.candidate_file_sha256")
    if candidate.key?("file_sha256")
      check(record["candidate_file_sha256"] == candidate["file_sha256"],
            "verification_record: candidate_file_sha256 mismatch")
    else
      check_manifest_revision_consistency(
        record["candidate_file_sha256"], candidate,
        "verification_record: candidate_file_sha256 does not match candidate revision"
      )
    end
  end
  return unless record.key?("reviews") && !record["reviews"].nil?

  reviews = record["reviews"]
  check(reviews.is_a?(Array) && reviews.all? { |item| item.is_a?(Hash) },
        "verification_record: reviews must be an array of objects")
  reviews.each do |review|
    executor = review["executor"]
    check(executor.is_a?(String) && !executor.strip.empty?, "verification_record.reviews: missing executor")
    rev = review["candidate_revision"]
    check(rev.is_a?(String) && !rev.strip.empty?, "verification_record.reviews: missing candidate_revision")
    check(rev == candidate.fetch("revision"), "verification_record: stale review candidate revision")
    if review.key?("candidate_file_sha256") && !review["candidate_file_sha256"].nil?
      validate_file_sha256_map(review["candidate_file_sha256"], "verification_record.reviews.candidate_file_sha256")
      if candidate.key?("file_sha256")
        check(review["candidate_file_sha256"] == candidate["file_sha256"],
              "verification_record: review candidate_file_sha256 mismatch")
      else
        check_manifest_revision_consistency(
          review["candidate_file_sha256"], candidate,
          "verification_record: review candidate_file_sha256 does not match candidate revision"
        )
      end
    end
    if review.key?("track") && !review["track"].nil?
      check(review["track"].is_a?(String) && !review["track"].strip.empty?,
            "verification_record.reviews: invalid track")
    end
    if review.key?("mode") && !review["mode"].nil?
      check(review["mode"].is_a?(String) && !review["mode"].strip.empty?,
            "verification_record.reviews: invalid mode")
    end
    if review.key?("methods") && !review["methods"].nil?
      methods = review["methods"]
      check(methods.is_a?(Array) && methods.all? { |m| m.is_a?(String) && !m.strip.empty? },
            "verification_record.reviews: methods must be an array of nonempty strings")
    end
  end
end

def validate_delivery_record(record, candidate)
  check(record.fetch("candidate_revision") == candidate.fetch("revision"),
        "delivery_record: stale candidate revision")
  status = record.fetch("status")
  check(status.is_a?(String) && !status.strip.empty?,
        "delivery_record: status must be a nonempty string")
  check(record.fetch("actions").is_a?(Array),
        "delivery_record: actions must be an array")
  check(record.fetch("pending_authorizations").is_a?(Array),
        "delivery_record: pending_authorizations must be an array")
  if record.key?("candidate_file_sha256") && !record["candidate_file_sha256"].nil?
    validate_file_sha256_map(record["candidate_file_sha256"], "delivery_record.candidate_file_sha256")
    if candidate.key?("file_sha256")
      check(record["candidate_file_sha256"] == candidate["file_sha256"],
            "delivery_record: candidate_file_sha256 mismatch")
    else
      check_manifest_revision_consistency(
        record["candidate_file_sha256"], candidate,
        "delivery_record: candidate_file_sha256 does not match candidate revision"
      )
    end
  end
end

def record_stage_event(record_dir, command, name, step, request_parsed, request_value, raw_input, payload)
  FileUtils.mkdir_p(record_dir)
  existing_seqs = Dir.children(record_dir).map do |entry|
    match = entry.match(/\A(\d+)-.*\.json\z/)
    match ? match[1].to_i : 0
  end
  seq = (existing_seqs.max || 0) + 1
  step_slug = step.to_s.gsub(/[^a-zA-Z0-9_-]/, "_")
  cmd_slug = command.to_s.gsub(/[^a-zA-Z0-9_-]/, "_")
  filename = format("%03d-%s-%s.json", seq, step_slug, cmd_slug)
  ok = payload[:ok] == true
  recorded_at = Time.now.utc.iso8601
  entry = {
    "seq" => seq,
    "recorded_at" => recorded_at,
    "command" => command,
    "playbook" => name,
    "step" => step,
    "ok" => ok,
    "exit_code" => ok ? 0 : 1
  }
  if request_parsed
    entry["request"] = request_value
  else
    entry["raw_request"] = raw_input
  end
  entry["receipt"] = payload
  File.write(File.join(record_dir, filename), "#{JSON.pretty_generate(entry)}\n")

  summary = {
    "seq" => seq,
    "recorded_at" => recorded_at,
    "command" => command,
    "playbook" => name,
    "step" => step,
    "ok" => ok,
    "exit_code" => entry["exit_code"],
    "file" => filename
  }
  summary["verdict"] = payload[:verdict] if payload.key?(:verdict)
  summary["next"] = payload[:next] if payload.key?(:next)
  summary["invalidate"] = payload[:invalidate] if payload.key?(:invalidate)
  summary["error"] = payload[:error] if payload.key?(:error)
  File.open(File.join(record_dir, "index.jsonl"), "a") { |file| file.puts(JSON.generate(summary)) }
end

def parse_iso8601(value)
  return nil unless value.is_a?(String) && !value.strip.empty?

  Time.iso8601(value)
rescue ArgumentError
  nil
end

def summarize_record_dir(record_dir, config = nil)
  check(File.directory?(record_dir), "record_dir is not a directory: #{record_dir}")
  numbered = Dir.children(record_dir).each_with_object([]) do |entry, items|
    match = entry.match(/\A(\d+)-.*\.json\z/)
    next unless match

    path = File.join(record_dir, entry)
    next unless File.file?(path)

    items << [match[1].to_i, entry, path]
  end.sort_by { |seq, entry, _| [seq, entry] }
  check(!numbered.empty?, "no stage records found in #{record_dir}")

  records = numbered.map do |_, entry, path|
    parsed = JSON.parse(File.read(path))
    check(parsed.is_a?(Hash) && parsed["receipt"].is_a?(Hash), "invalid stage record: #{entry}")
    parsed
  end

  playbook = nil
  current_step = nil
  next_step = nil
  completed_steps = []
  triggered_skills = []
  latest_verdict = nil
  latest_artifacts = {}
  rollbacks = 0
  failed_events = 0

  records.each do |entry|
    if entry["ok"] != true
      failed_events += 1
      next
    end

    playbook = entry["playbook"] if entry["playbook"].is_a?(String)
    command = entry["command"]
    step = entry["step"]
    receipt = entry["receipt"]
    request = entry["request"]
    if request.is_a?(Hash) && request["artifacts"].is_a?(Hash)
      latest_artifacts = request["artifacts"].dup
    end

    if command == "enter"
      current_step = step
      next_step = step
      tracks = receipt["tracks"]
      if tracks.is_a?(Array)
        tracks.each do |track|
          next unless track.is_a?(Hash)

          if track["when"] != "always" && track["skill"].is_a?(String)
            triggered_skills << track["skill"] unless triggered_skills.include?(track["skill"])
          end
          methods = track["methods"]
          next unless methods.is_a?(Array)

          methods.each do |method|
            next unless method.is_a?(Hash) && method["skill"].is_a?(String)

            triggered_skills << method["skill"] unless triggered_skills.include?(method["skill"])
          end
        end
      end
    elsif command == "finish"
      current_step = step
      next_step = receipt["next"]
      latest_verdict = receipt["verdict"] if receipt.key?("verdict")
      invalidated = receipt["invalidate"]
      if invalidated.is_a?(Array) && !invalidated.empty?
        rollbacks += 1
        invalidated.each { |key| latest_artifacts.delete(key) }
        playbook_steps = config.is_a?(Hash) ? config.dig("playbooks", playbook, "steps") : nil
        target_order = playbook_steps.is_a?(Array) ? playbook_steps.index(next_step) : nil
        if target_order
          completed_steps.reject! do |done_step|
            step_order = playbook_steps.index(done_step)
            step_order && step_order >= target_order
          end
        else
          target_index = completed_steps.index(next_step)
          completed_steps = completed_steps.take(target_index) if target_index
        end
      else
        completed_steps << step unless completed_steps.include?(step)
      end
    end
  end

  playbook ||= records.last["playbook"]
  status = if next_step == "done"
             "done"
           elsif next_step == "halt"
             "halted"
           else
             "in_progress"
           end

  started_at = records.first["recorded_at"]
  updated_at = records.last["recorded_at"]
  start_time = parse_iso8601(started_at)
  end_time = parse_iso8601(updated_at)
  elapsed_seconds = start_time && end_time ? [(end_time - start_time).round, 0].max : nil

  candidate = latest_artifacts["candidate"]
  candidate_revision = candidate.is_a?(Hash) ? candidate["revision"] : nil
  delivery = latest_artifacts["delivery_record"]
  delivery_status = delivery.is_a?(Hash) ? delivery["status"] : nil
  pending_auths = delivery.is_a?(Hash) && delivery["pending_authorizations"].is_a?(Array) ?
                    delivery["pending_authorizations"] : []
  last_error = records.last["ok"] == true ? nil : records.last["receipt"]["error"]

  {
    playbook: playbook,
    status: status,
    current_step: current_step,
    next_step: next_step,
    completed_steps: completed_steps,
    events_total: records.length,
    failed_events: failed_events,
    rollbacks: rollbacks,
    started_at: started_at,
    updated_at: updated_at,
    elapsed_seconds: elapsed_seconds,
    triggered_skills: triggered_skills,
    candidate_revision: candidate_revision,
    latest_verdict: latest_verdict,
    delivery_status: delivery_status,
    pending_authorizations: pending_auths,
    last_error: last_error
  }
end

def execute(config, command, name, step, request, options = {})
  stages = config.fetch("stages")
  playbook = config.fetch("playbooks").fetch(name)
  steps = playbook.fetch("steps")
  index = steps.index(step)
  check(index, "#{name}: unknown step #{step}")
  check(request.is_a?(Hash), "request must be an object")
  artifacts = request.fetch("artifacts")
  check(artifacts.is_a?(Hash), "artifacts must be an object")

  requirements = stages.values.to_h { |stage| [stage.fetch("output"), stage.fetch("required_fields")] }
  requirements["brief"] = ["revision", *playbook.fetch("brief_fields")]
  requirements["candidate"] = ["revision"]
  stage = stages[step]
  # Scenario-specific steps consume the preceding handoff, if any.
  inputs = if stage
             stage.fetch("inputs")
           elsif index.zero?
             []
           else
             previous = steps[index - 1]
             stages.key?(previous) ? [stages.fetch(previous).fetch("output")] : [playbook.fetch("produces").fetch(previous)]
           end
  inputs.each { |input| artifact(artifacts, input, requirements.fetch(input, [])) }
  if artifacts.key?("brief") && inputs.include?("plan_record")
    brief = artifact(artifacts, "brief", requirements.fetch("brief"))
    check(artifacts.fetch("plan_record").fetch("brief_revision") == brief.fetch("revision"),
          "plan_record: stale brief revision")
  end

  output = stage ? stage.fetch("output") : playbook.fetch("produces").fetch(step)
  candidate_checked = false
  if inputs.include?("candidate")
    verify_candidate_artifact(artifacts.fetch("candidate"), options)
    candidate_checked = true
  end
  if step == "deliver"
    verification = artifact(artifacts, "verification_record", requirements.fetch("verification_record"))
    candidate = artifact(artifacts, "candidate", requirements.fetch("candidate"))
    validate_verification_record(verification, candidate)
    check(verification.fetch("verdict") == "pass",
          "deliver requires verification_record verdict pass")
  end

  if command == "enter"
    check(!options[:verify_candidate] || candidate_checked,
          "--verify-candidate requires a step that consumes or produces candidate")
    risks = request.fetch("risks", [])
    check(risks.is_a?(Array), "risks must be an array")
    triggers = playbook.fetch("triggers", {})
    selected = lambda do |spec|
      condition = spec.fetch("when")
      condition == "always" || (risks & triggers.fetch(condition)).any?
    end
    overrides = request.fetch("skill_bindings", {})
    check(overrides.is_a?(Hash), "request skill_bindings must be an object")
    bindings = config.fetch("skill_bindings", {}).merge(overrides)
    calls = (stage&.fetch("tracks") || []).each_with_object([]) do |track, calls|
      methods = track.fetch("methods", []).select(&selected)
      next unless selected.call(track) || !methods.empty?

      call = resolve_calls([track.reject { |key, _| key == "methods" }], bindings).first
      call["methods"] = resolve_calls(methods, bindings) unless methods.empty?
      calls << call
    end
    return { step: step, inputs: inputs, output: output, tracks: calls,
             merge: stage&.fetch("merge"), exit: stage&.fetch("exit") }
  end

  record = artifact(artifacts, output, requirements.fetch(output, []))
  if output == "candidate"
    verify_candidate_artifact(record, options)
    candidate_checked = true
  end
  check(!options[:verify_candidate] || candidate_checked,
        "--verify-candidate requires a step that consumes or produces candidate")
  if step == "plan"
    check(record.fetch("brief_revision") == artifacts.fetch("brief").fetch("revision"),
          "plan_record: stale brief revision")
  elsif step == "verify"
    validate_verification_record(record, artifacts.fetch("candidate"))
    verdict = record.fetch("verdict")
    target = playbook.fetch("on_verify").fetch(verdict) { raise ArgumentError, "unknown verdict: #{verdict}" }
    # A rollback invalidates the target output and every downstream handoff.
    invalidated = if TERMINALS.include?(target) || steps.index(target) > index
                    []
                  else
                    steps.drop(steps.index(target)).map do |affected|
                      stages[affected]&.fetch("output") || playbook.fetch("produces").fetch(affected)
                    end
                  end
    return { step: step, verdict: verdict, next: target, invalidate: invalidated }
  elsif step == "deliver"
    validate_delivery_record(record, artifacts.fetch("candidate"))
  end
  next_step = index + 1 < steps.length ? steps.fetch(index + 1) : "done"
  { step: step, next: next_step, invalidate: [] }
end

begin
  config = YAML.safe_load(File.read(CONFIG_PATH))
  validate_config(config)
  positional, options = parse_args(ARGV)
  command = positional.first
  result = case command
           when "validate"
             check(positional.length == 1 && options.empty?, USAGE)
             { playbooks: config.fetch("playbooks").keys }
           when "validate-skills"
             check(positional.length == 1 && options.empty?, USAGE)
             tracks = config.fetch("stages").values.flat_map { |stage| stage.fetch("tracks") }
             specs = tracks.flat_map { |track| skill_specs(track) }
             calls = resolve_calls(specs.uniq { |spec| spec.fetch("skill") },
                                   config.fetch("skill_bindings", {}))
             { skills: calls.to_h { |call| [call.fetch("skill"), call.fetch("invocation").fetch("path")] } }
           when "status"
             check(positional.length == 1 && options.key?(:record_dir) &&
                   !options.key?(:verify_candidate) && !options.key?(:base_dir), USAGE)
             summarize_record_dir(options[:record_dir], config)
           when "candidate-manifest"
             check(!options.key?(:record_dir) && !options.key?(:verify_candidate), USAGE)
             build_candidate_manifest(positional.drop(1), options[:base_dir] || CONFIG_DIR)
           when "enter", "finish"
             check(positional.length == 3, USAGE)
             check(!options.key?(:base_dir) || options[:verify_candidate],
                   "--base-dir requires --verify-candidate for enter and finish")
             name, step = positional[1], positional[2]
             raw_input = $stdin.read
             request_parsed = false
             request_value = nil
             begin
               request_value = JSON.parse(raw_input)
               request_parsed = true
               step_result = execute(config, command, name, step, request_value, options)
               if options[:record_dir]
                 record_stage_event(options[:record_dir], command, name, step,
                                    request_parsed, request_value, raw_input, { ok: true }.merge(step_result))
               end
               step_result
             rescue ArgumentError, KeyError, TypeError, SystemCallError, JSON::ParserError => error
               if options[:record_dir]
                 begin
                   record_stage_event(options[:record_dir], command, name, step,
                                      request_parsed, request_value, raw_input, { ok: false, error: error.message })
                 rescue SystemCallError
                   # Preserve the original stage error if recording itself also fails.
                 end
               end
               raise
             end
           else
             raise ArgumentError, USAGE
           end
  puts JSON.generate({ ok: true }.merge(result))
rescue ArgumentError, KeyError, TypeError, SystemCallError, JSON::ParserError, Psych::Exception => error
  warn JSON.generate(ok: false, error: error.message)
  exit 1
end
