// Just enough JSON for the CLI: what Python's json.dumps writes, NaN and Infinity included.
#pragma once

#include <cstdlib>
#include <map>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace json {

struct Value {
    enum Kind { Null, Bool, Number, String, Array, Object } kind = Null;
    std::string text;  // a string's value, or a number's own digits
    std::vector<Value> items;
    std::map<std::string, Value> fields;

    double number() const {
        if (kind != Number) throw std::runtime_error("expected a number");
        return std::strtod(text.c_str(), nullptr);
    }
    long long integer() const {
        if (kind != Number) throw std::runtime_error("expected a whole number");
        return std::stoll(text);
    }
    const Value& operator[](const std::string& key) const {
        auto found = fields.find(key);
        if (kind != Object || found == fields.end()) throw std::runtime_error("missing " + key);
        return found->second;
    }
};

class Reader {
public:
    explicit Reader(std::string_view text) : text_(text) {}

    Value read() {
        Value value = next();
        skip();
        if (at_ < text_.size()) fail();
        return value;
    }

private:
    std::string_view text_;
    std::size_t at_ = 0;

    [[noreturn]] void fail() { throw std::runtime_error("bad JSON at " + std::to_string(at_)); }
    void skip() {
        while (at_ < text_.size() && std::string_view(" \t\r\n").find(text_[at_]) != text_.npos)
            ++at_;
    }
    bool take(std::string_view word) {
        if (text_.substr(at_, word.size()) != word) return false;
        at_ += word.size();
        return true;
    }
    void expect(char c) {
        skip();
        if (!take(std::string_view(&c, 1))) fail();
    }

    Value next() {
        skip();
        Value value;
        if (take("null")) return value;
        if (take("true") || take("false")) {
            value.kind = Value::Bool;
            return value;
        }
        if (take("[")) {
            value.kind = Value::Array;
            skip();
            if (take("]")) return value;
            do value.items.push_back(next());
            while (skip(), take(","));
            expect(']');
            return value;
        }
        if (take("{")) {
            value.kind = Value::Object;
            skip();
            if (take("}")) return value;
            do {
                skip();
                std::string key = string();
                expect(':');
                value.fields[key] = next();
            } while (skip(), take(","));
            expect('}');
            return value;
        }
        if (at_ < text_.size() && text_[at_] == '"') {
            value.kind = Value::String;
            value.text = string();
            return value;
        }
        value.kind = Value::Number;  // strtod reads NaN, Infinity and -Infinity too
        std::size_t start = at_;
        while (at_ < text_.size() && std::string_view("-+.eEaINfinty0123456789").find(
                                         text_[at_]) != text_.npos)
            ++at_;
        if (at_ == start) fail();
        value.text = std::string(text_.substr(start, at_ - start));
        return value;
    }

    std::string string() {
        if (!take("\"")) fail();
        std::string out;
        while (at_ < text_.size() && text_[at_] != '"') {
            char c = text_[at_++];
            if (c == '\\') {
                if (at_ >= text_.size()) fail();
                char e = text_[at_++];
                std::string_view from = "\"\\/bfnrt", to = "\"\\/\b\f\n\r\t";
                if (from.find(e) == from.npos) fail();  // \u isn't needed: lot ids are ASCII
                c = to[from.find(e)];
            }
            out += c;
        }
        if (!take("\"")) fail();
        return out;
    }
};

inline std::string quote(std::string_view text) {
    std::string out = "\"";
    for (char c : text) {
        if (c == '"' || c == '\\') out += '\\';
        out += c;
    }
    return out + "\"";
}

}  // namespace json
